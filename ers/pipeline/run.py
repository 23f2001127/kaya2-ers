"""The pipeline (T4.2, MD §5.3): S1 on new documents → persist → S3 updates for resolved promises → beliefs → S4 →
S5 (plan + chases) → persist the run.

Idempotent: the run id is a hash of the inputs (as_of, items, evidence, posteriors, commitments, seed, settings);
an existing run with that id is returned as is. Writes happen in two transactions: (1) extraction results, review
tasks and reliability updates; (2) the run and its pending approvals. Everything between is computed from state,
so a crash anywhere replays to the same result.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from ers.audit.log import audited
from ers.common import provenance as prov
from ers.common.confidence import make_confidence
from ers.common.dates import to_offset
from ers.common.envelope import make_envelope
from ers.common.io import sha256_of
from ers.pipeline import state as ST
from ers.pipeline.beliefs import build_beliefs
from ers.schema import Envelope, PipelineResult, ReviewTask
from ers.schema.core import Stage
from ers.specialists.extractor import service as S1
from ers.specialists.extractor.registry import Registry
from ers.specialists.forecaster.fit import fit_history as fit_forecaster
from ers.specialists.planner import service as S5
from ers.specialists.reliability import service as S3
from ers.specialists.reliability.model import fit_history as fit_reliability
from ers.specialists.simulator import service as S4
from ers.state.repo import Repo


@dataclass
class PipelineConfig:
    seed: int = 0
    n_scenarios: int = 10_000
    shapley_scenarios: int = 2_000
    shapley_permutations: int = 200
    planner: dict = field(default_factory=dict)        # planner overrides (greedy/milp/oos scenarios, ...)
    chases: bool = True

    @classmethod
    def fast(cls, seed: int = 0) -> PipelineConfig:
        """Replay profile: smaller samples so a daily run takes seconds."""
        return cls(seed=seed, n_scenarios=3000, shapley_scenarios=800, shapley_permutations=40,
                   planner={"greedy_scenarios": 1500, "milp_scenarios": 150, "oos_scenarios": 3000,
                            "milp_time_limit_s": 20})

    def sim(self) -> dict:
        return {"n_scenarios": self.n_scenarios, "seed": self.seed, "shapley_scenarios": self.shapley_scenarios,
                "shapley_permutations": self.shapley_permutations}


class _FailOnce:
    """Wraps the extraction backend: raises for documents flagged by a TOOL_FAILURE event (simulated outage)."""

    def __init__(self, inner, fail: set[str]):
        self.inner, self.fail, self.model = inner, fail, inner.model

    def extract(self, doc, registry_summary, pp):
        if doc.doc_id in self.fail:
            raise ConnectionError(f"simulated extractor outage for {doc.doc_id}")
        return self.inner.extract(doc, registry_summary, pp)


def _item_start(st: ST.ProjectState) -> dict[str, float]:
    pkg = st.meta.get("package") or {}
    if not pkg.get("award_date"):
        return {}
    off = max(to_offset(date.fromisoformat(pkg["award_date"]), st.project.as_of), 0.0)
    return {i: off for i in pkg.get("items", []) if any(it.item_id == i and it.vendor_id is None for it in st.items)}


def _close_failed_tasks(repo: Repo, project_id: str, doc_id: str) -> None:
    """A document that failed before and has now been extracted: its EXTRACTION_FAILED task is resolved by the
    retry (recorded as such, so the review queue only holds what still needs a person)."""
    for t in repo.list("review_tasks", project_id, ReviewTask):
        if t.kind == "EXTRACTION_FAILED" and t.status == "OPEN" and t.refs == [doc_id]:
            repo.put("review_tasks", project_id, t.task_id, t.model_copy(update={"status": "RESOLVED"}))
            repo.put("review_resolutions", project_id, t.task_id, {
                "task_id": t.task_id, "resolution": "automatic retry succeeded", "resolver": "pipeline",
                "item_id": None, "dismissed": False})


def extract_new(repo: Repo, project_id: str, llm=None) -> list[str]:
    """S1 on pending documents; persists events/tasks; retries failed documents next time. Returns warnings."""
    st = ST.load(repo, project_id)
    pending = ST.pending_documents(repo, project_id)
    if not pending:
        return []
    if llm is None:
        from ers.specialists.extractor.local import get_llm
        llm = get_llm()
    fail = set(st.meta.get("fail_once", []))
    env = S1.extract_promises(pending, Registry(st.items, st.vendors), st.events, llm=_FailOnce(llm, fail))
    failed = {r.doc_id for r in env.result.rejected if r.reason in ("EXTRACTION_FAILED", "REFUSAL")}
    with repo.transaction():
        for ev in env.result.events:
            repo.put("promise_events", project_id, ev.event_id, ev)
        for t in env.result.review_tasks:
            if repo.get("review_tasks", project_id, t.task_id) is None:
                repo.put("review_tasks", project_id, t.task_id, t)
        for d in pending:
            if d.doc_id not in failed:
                raw = repo.get("documents", project_id, d.doc_id)
                repo.put("documents", project_id, d.doc_id, {**raw, "_status": "EXTRACTED",
                                                             "_backend": env.llm_usage.model if env.llm_usage else None})
                _close_failed_tasks(repo, project_id, d.doc_id)
        meta = repo.get("meta", project_id, "meta")
        meta["fail_once"] = sorted(set(meta.get("fail_once", [])) - {d.doc_id for d in pending})
        repo.put("meta", project_id, "meta", meta)
    return env.warnings


def update_reliability(repo: Repo, project_id: str) -> int:
    """S3 online updates for live promises whose milestone has now happened (idempotent per event id)."""
    st = ST.load(repo, project_id)
    rm = fit_reliability(st.world)
    actual = {}
    for it in st.items:
        for r in it.stages:
            if r.status == "COMPLETE" and r.actual_finish and r.actual_finish <= st.project.as_of:
                actual[(it.item_id, r.stage.value)] = r.actual_finish
    usable = [e for e in st.events if e.event_type == "PROMISE" and e.item_id and e.vendor_id and e.promised_date
              and "RETRACTION" not in e.flags and (e.item_id, e.stage.value) in actual
              and (e.promised_date - e.stated_at).days > 0]
    per_item: dict[str, int] = {}
    for e in usable:
        per_item[e.item_id] = per_item.get(e.item_id, 0) + 1
    n = 0
    with repo.transaction():
        for e in sorted(usable, key=lambda x: x.event_id):
            if repo.seen(f"s3:actual:{e.event_id}"):
                continue
            S3.update_with_actual(e.vendor_id, e.event_id, actual[(e.item_id, e.stage.value)], promise=e,
                                  history=rm, item_promise_count=per_item[e.item_id], repo=repo,
                                  project_id=project_id)
            n += 1
    return n


@dataclass
class ProjectInputs:
    state: ST.ProjectState
    forecaster: object
    reliability: object
    beliefs: list
    notes: list[str]
    sim: dict


def project_inputs(repo: Repo, project_id: str, cfg: PipelineConfig | None = None,
                   st: ST.ProjectState | None = None) -> ProjectInputs:
    """Everything a specialist needs about a project in state: fitted S2/S3 models, beliefs, simulator settings."""
    cfg = cfg or PipelineConfig()
    st = st or ST.load(repo, project_id)
    fm, rm = fit_forecaster(st.world, persist=False), fit_reliability(st.world)
    beliefs, notes = build_beliefs(st.items, st.project.as_of, fm, rm, st.events, seed=cfg.seed, repo=repo,
                                   project_id=project_id)
    return ProjectInputs(st, fm, rm, beliefs, notes, {**cfg.sim(), "item_start": _item_start(st)})


def _inputs_hash(st: ST.ProjectState, repo: Repo, cfg: PipelineConfig) -> str:
    return sha256_of({"project": st.project.model_dump(mode="json"),
                      "catalog": [a.model_dump(mode="json") for a in st.catalog],
                      "activities": [a.model_dump(mode="json") for a in st.activities],
                      "as_of": st.project.as_of.isoformat(), "items": [i.model_dump(mode="json") for i in st.items],
                      "events": sha256_of(sorted((e.event_id, e.model_dump_json()) for e in st.events)),
                      "posteriors": repo.list("vendor_posteriors", st.project.project_id),
                      "committed": sorted(a.action_id for a in st.committed), "cfg": cfg.__dict__})


@audited("suite", "run_pipeline")
def run_pipeline(project_id: str, *, repo: Repo, config: PipelineConfig | None = None, llm=None
                 ) -> Envelope[PipelineResult]:
    cfg = config or PipelineConfig()
    warnings = extract_new(repo, project_id, llm)
    update_reliability(repo, project_id)
    st = ST.load(repo, project_id)
    run_id = "run_" + _inputs_hash(st, repo, cfg)[:16]
    stored = repo.get("runs", project_id, run_id)
    if stored is None:
        inp = project_inputs(repo, project_id, cfg, st)
        fm, rm, beliefs, notes, sim = inp.forecaster, inp.reliability, inp.beliefs, inp.notes, inp.sim
        risk_env = S4.simulate_energization(st.project, beliefs, st.activities, sim, items=st.items,
                                            committed=st.committed)
        plan_env = S5.recommend_recovery(st.project, beliefs, st.activities, st.catalog, items=st.items,
                                         committed=st.committed, settings=sim, seed=cfg.seed, forecaster=fm,
                                         reliability=rm, repo=None, planner_overrides=cfg.planner)
        chases = []
        if cfg.chases:
            chases = S5.plan_chases(st.project, beliefs, st.activities, st.catalog, items=st.items, reliability=rm,
                                    committed=st.committed, settings=sim, seed=cfg.seed, forecaster=fm,
                                    planner_overrides=cfg.planner).result
        dist = S4.energization_distribution(st.project, beliefs, st.activities, sim, committed=st.committed)
        tasks = [t for t in st.review_tasks if t.status == "OPEN"]
        result = PipelineResult(run_id=run_id, project_id=project_id, as_of=st.project.as_of, risk=risk_env.result,
                                plan=plan_env.result, chases=chases, review_tasks=tasks,
                                warnings=sorted(set(warnings + notes + risk_env.warnings + plan_env.warnings)))
        with repo.transaction():
            pending = {c.approval_id: next(a for a in st.catalog if a.action_id == c.action_id)
                       for c in plan_env.result.chosen if c.approval_id}
            from ers.specialists.planner.approvals import register_pending
            if pending:
                register_pending(repo, project_id, pending, run_id)
            repo.put("runs", project_id, run_id, result)
            repo.put("snapshots", project_id, run_id, {"run_id": run_id, **dist})
            meta = repo.get("meta", project_id, "meta")
            meta["last_run_id"] = run_id
            repo.put("meta", project_id, "meta", meta)
        conf = make_confidence({"c_sim": risk_env.confidence.score, "c_plan": plan_env.confidence.score},
                               "simulator confidence · planner confidence")
    else:
        result = PipelineResult.model_validate(stored)
        conf = make_confidence({"c_cached": 1.0}, "identical inputs: stored run returned")
    reasons = []
    if result.review_tasks:
        reasons.append(f"{len(result.review_tasks)} open review task(s)")
    if result.plan and any(c.requires_approval for c in result.plan.chosen):
        reasons.append("recovery actions await approval")
    provs = [prov.input_ref(f"state:{project_id}", note=f"run {run_id} as of {result.as_of}"),
             prov.model("ers-pipeline", "1.0", cfg.seed)]
    return make_envelope("suite", "run_pipeline", result.as_of, result, conf, provs, 0.0,
                         extra_human_reasons=reasons, warnings=result.warnings, seed=cfg.seed)


def open_task(repo: Repo, project_id: str, task: ReviewTask) -> None:
    if repo.get("review_tasks", project_id, task.task_id) is None:
        repo.put("review_tasks", project_id, task.task_id, task)


__all__ = ["PipelineConfig", "run_pipeline", "extract_new", "update_reliability", "Stage"]
