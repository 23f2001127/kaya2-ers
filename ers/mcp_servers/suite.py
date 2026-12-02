"""`ers-suite`: every specialist tool plus project-scoped tools over the state store (T5.3).

Project tools take a `project_id` (a generated world under data/generated/<project_id>, initialized into state on
first use) and answer from the stored evidence: the latest run, status, review queue, approvals, and convenience
tools for the three questions a project manager (or Kaya's Amber agent) asks most.
"""

from datetime import datetime

from mcp.server.mcpserver import MCPServer

from ers.common import provenance as prov
from ers.common.confidence import make_confidence
from ers.common.envelope import make_envelope
from ers.mcp_servers.base import envelope_tool, make_server
from ers.mcp_servers.tools import SPECIALIST_REGISTRARS
from ers.pipeline import project as PRJ
from ers.pipeline.project import PROFILES, generated_dir  # noqa: F401  (re-exported for callers and tests)
from ers.schema import Document, ReviewTask, StatusSummary


def _repo():
    return PRJ.open_repo()


_ensure, _cfg, _latest = PRJ.ensure, PRJ.config, PRJ.latest


def _wrap(tool: str, as_of, result, note: str, conf: float = 1.0, reasons=None, warnings=None):
    return make_envelope("suite", tool, as_of, result, make_confidence({"c": conf}, note),
                         [prov.input_ref("state", note=note)], 0.0, extra_human_reasons=reasons or [],
                         warnings=warnings or [])


def register_project_tools(server: MCPServer) -> None:
    from ers.pipeline import run as RUN
    from ers.pipeline import state as ST
    from ers.specialists.planner import approvals as AP

    @envelope_tool("suite")
    def run_pipeline(project_id: str, new_documents: list[Document] | None = None, profile: str = "fast",
                     seed: int = 0):
        """Use to refresh everything for a project: extract new documents, update vendor reliability, rebuild
        beliefs, simulate energization risk, and plan recovery actions and calls. Optional new_documents are added
        first. profile: fast (seconds) or full (10k scenarios). Returns the PipelineResult (risk, plan, chases,
        open review tasks)."""
        repo = _repo()
        _ensure(repo, project_id)
        for d in new_documents or []:
            if repo.get("documents", project_id, d.doc_id) is None:
                repo.put("documents", project_id, d.doc_id, {**d.model_dump(mode="json"), "_status": "PENDING"})
        return RUN.run_pipeline(project_id, repo=repo, config=_cfg(profile, seed))

    @envelope_tool("suite")
    def get_latest_run(project_id: str):
        """Use first when asked about a project's energization risk: the most recent stored run (probability of
        hitting the target, quantile dates, expected and tail delay cost, per-item risk owners with sources,
        recommended actions and calls). Runs the pipeline if none exists yet."""
        repo = _repo()
        _ensure(repo, project_id)
        r = _latest(repo, project_id)
        if r is None:
            return RUN.run_pipeline(project_id, repo=repo, config=_cfg("fast"))
        return _wrap("get_latest_run", r.as_of, r, f"stored run {r.run_id}",
                     reasons=[f"{len(r.review_tasks)} open review task(s)"] if r.review_tasks else [])

    @envelope_tool("suite")
    def get_project_status(project_id: str):
        """Use for a one-line status: latest P(on time) and expected delay cost, open review tasks, pending
        approvals, committed actions, processed events."""
        repo = _repo()
        _ensure(repo, project_id)
        st = ST.load(repo, project_id)
        r = _latest(repo, project_id)
        current = {c.approval_id for c in (r.plan.chosen if r and r.plan else []) if c.approval_id}
        pending = [x for x in repo.list(AP.PENDING_KIND, project_id) if x.get("status") == "PENDING_APPROVAL"
                   and x["approval_id"] in current]                  # the current plan's approvals only
        s = StatusSummary(project_id=project_id, as_of=st.project.as_of, last_run_id=r.run_id if r else None,
                          p_on_time=r.risk.p_on_time if r else None,
                          expected_delay_cost=r.risk.expected_delay_cost if r else None,
                          open_review_tasks=sum(t.status == "OPEN" for t in st.review_tasks),
                          pending_approvals=len(pending), committed_actions=[a.action_id for a in st.committed],
                          processed_events=repo.processed_count(project_id, "replay:"))
        return _wrap("get_project_status", st.project.as_of, s, "state summary")

    @envelope_tool("suite")
    def list_review_tasks(project_id: str, status: str = "OPEN"):
        """Use to see what needs a person: ambiguous links or dates, conflicting vendor statements, failed
        extractions, missing updates. status: OPEN | RESOLVED | DISMISSED | ALL."""
        repo = _repo()
        _ensure(repo, project_id)
        tasks = [t for t in repo.list("review_tasks", project_id, ReviewTask) if status == "ALL" or t.status == status]
        return _wrap("list_review_tasks", ST.load(repo, project_id).project.as_of, tasks, f"{len(tasks)} tasks")

    @envelope_tool("suite")
    def resolve_review_task(project_id: str, task_id: str, resolution: str, resolver: str, dismiss: bool = False,
                            item_id: str | None = None):
        """Use ONLY after a person has decided how to resolve a review task; records who resolved it and how.
        For an ambiguous link, item_id is the item the person picked (the event is relinked for later runs)."""
        repo = _repo()
        t = PRJ.resolve_review_task(repo, project_id, task_id, resolution, resolver, dismiss, item_id)
        return _wrap("resolve_review_task", ST.load(repo, project_id).project.as_of, t, f"resolved by {resolver}")

    @envelope_tool("suite")
    def approve_action(project_id: str, approval_id: str, approver: str, decision: str, idempotency_key: str):
        """Use ONLY when a named person has explicitly approved or rejected a recommended action. decision:
        APPROVE | REJECT. Repeating the same idempotency_key does nothing (no action is ever committed twice).
        Approved actions are included in every later run."""
        from ers.specialists.planner import service as S5
        repo = _repo()
        return S5.approve_action(approval_id, approver, decision, idempotency_key, repo=repo, project_id=project_id,
                                 as_of=ST.load(repo, project_id).project.as_of)

    @envelope_tool("suite")
    def ingest_document(project_id: str, text: str, sender: str | None = None, subject: str | None = None,
                        received_at: datetime | None = None, kind: str = "EMAIL"):
        """Use when someone pastes a new vendor email/transcript and asks "what changed?". Adds the document,
        extracts its commitments (quotes verified), re-runs the pipeline, and returns what changed: the new
        events, the change in P(on time) and expected delay cost, items whose expected arrival moved, and the
        new plan."""
        return PRJ.ingest_document(_repo(), project_id, text, sender=sender, subject=subject,
                                   received_at=received_at, kind=kind)

    @envelope_tool("suite")
    def recommend_for_project(project_id: str, budget: float | None = None, call_budget: int | None = None):
        """Use for "we have $X: what should we do, and who should I call today?" on a project in state. Returns
        the recovery plan within the budget (catalog offers only, out-of-sample checked, approvals required) and
        the ranked call list by expected value of information."""
        from ers.specialists.planner import service as S5
        repo = _repo()
        _ensure(repo, project_id)
        cfg = _cfg("fast")
        inp = RUN.project_inputs(repo, project_id, cfg)
        st = inp.state
        plan = S5.recommend_recovery(st.project, inp.beliefs, st.activities, st.catalog, budget, items=st.items,
                                     committed=st.committed, settings=inp.sim, seed=cfg.seed,
                                     forecaster=inp.forecaster, reliability=inp.reliability, repo=repo,
                                     planner_overrides=cfg.planner)
        chases = S5.plan_chases(st.project, inp.beliefs, st.activities, st.catalog, call_budget, items=st.items,
                                reliability=inp.reliability, committed=st.committed, settings=inp.sim,
                                seed=cfg.seed, forecaster=inp.forecaster, planner_overrides=cfg.planner)
        out = {"plan": plan.result.model_dump(mode="json"), "calls": [c.model_dump(mode="json")
                                                                      for c in chases.result]}
        return make_envelope("suite", "recommend_for_project", st.project.as_of, out, plan.confidence,
                             plan.provenance + chases.provenance, 0.0,
                             extra_human_reasons=[plan.human_reason] if plan.needs_human else [],
                             warnings=plan.warnings + chases.warnings)

    @envelope_tool("suite")
    def what_if_for_project(project_id: str, overrides: dict[str, float]):
        """Use for "what if item X arrives N days late?" on a project in state; overrides: item_id → days."""
        from ers.specialists.simulator import service as S4
        repo = _repo()
        _ensure(repo, project_id)
        cfg = _cfg("fast")
        inp = RUN.project_inputs(repo, project_id, cfg)
        st = inp.state
        return S4.what_if(st.project, inp.beliefs, st.activities, overrides, {**inp.sim, "shapley": False},
                          items=st.items, committed=st.committed)

    @envelope_tool("suite")
    def vendor_report(project_id: str, vendor_id: str):
        """Use for "can we trust vendor X?" on a project: reliability from its history plus any updates learned
        from this project's resolved promises."""
        from ers.specialists.reliability import service as S3
        from ers.specialists.reliability.model import fit_history
        repo = _repo()
        _ensure(repo, project_id)
        st = ST.load(repo, project_id)
        return S3.score_vendor(vendor_id, fit_history(st.world), as_of=st.project.as_of, repo=repo,
                               project_id=project_id)

    @envelope_tool("suite")
    def award_for_project(project_id: str, risk_aversion: float = 0.0):
        """Use for "which bid should we award?" for the project's open package: compares the bids on file by total
        risk-adjusted cost (price + expected delay cost, quotes corrected for each bidder's track record)."""
        from ers.common.io import read_json
        from ers.schema import Bid
        from ers.specialists.award import service as S6
        repo = _repo()
        _ensure(repo, project_id)
        cfg = _cfg("fast")
        inp = RUN.project_inputs(repo, project_id, cfg)
        st = inp.state
        pkg = read_json(st.world / "catalog" / "bids.json")
        bids = [Bid.model_validate(b) for b in pkg["bids"]]
        return S6.risk_adjusted_award(pkg, bids, st.project, inp.beliefs, st.activities, risk_aversion,
                                      items=st.items, forecaster=inp.forecaster, reliability=inp.reliability,
                                      n_scenarios=cfg.n_scenarios, seed=cfg.seed)

    for f in (run_pipeline, get_latest_run, get_project_status, list_review_tasks, resolve_review_task,
              approve_action, ingest_document, recommend_for_project, what_if_for_project, vendor_report,
              award_for_project):
        server.add_tool(f)


SERVERS = {f"ers-{k}": [v] for k, v in SPECIALIST_REGISTRARS.items()}
SERVERS["ers-suite"] = [*SPECIALIST_REGISTRARS.values(), register_project_tools]


def build(name: str) -> MCPServer:
    key = name if name.startswith("ers-") else f"ers-{name}"
    if key not in SERVERS:
        raise ValueError(f"unknown server {name}; choose one of {sorted(SERVERS)}")
    return make_server(key, SERVERS[key])
