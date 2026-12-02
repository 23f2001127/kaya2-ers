"""Project-scoped operations over the state store, shared by the MCP suite and the HTTP API.

A project is a generated world under `data/generated/<project_id>` (or `ERS_GENERATED_DIR`), loaded into state on
first use. Nothing here contains model logic: it reads state, calls the pipeline / specialists and shapes results.
"""

from __future__ import annotations

import os
from datetime import datetime, time
from pathlib import Path
from typing import Any

from ers.common import provenance as prov
from ers.common.config import ROOT, get_settings
from ers.common.envelope import make_envelope
from ers.common.io import sha256_of
from ers.pipeline import run as RUN
from ers.pipeline import state as ST
from ers.schema import Document, Envelope, PipelineResult, ReviewTask
from ers.state.repo import Repo

PROFILES = ("fast", "full", "tiny")


_REPOS: dict[str, Repo] = {}
_AUDIT: dict[str, Repo] = {}


def _audit_sink(row: dict) -> None:
    if "repo" in _AUDIT:
        _AUDIT["repo"].audit(row)


def open_repo(path: str | Path | None = None, audit: bool = True) -> Repo:
    """The state store (`ERS_DB_PATH` or settings), one connection per path, with tool calls audited into the
    most recently opened store."""
    key = str(Path(path or get_settings().db_path).resolve())
    repo = _REPOS.get(key)
    if repo is None:
        repo = _REPOS[key] = Repo(key)
    if audit:
        from ers.audit.log import add_sink
        _AUDIT["repo"] = repo
        add_sink(_audit_sink)
    return repo


def generated_dir() -> Path:
    return Path(os.environ.get("ERS_GENERATED_DIR") or ROOT / get_settings().paths.generated)


def available_worlds() -> list[str]:
    g = generated_dir()
    return sorted(p.name for p in g.iterdir() if (p / "project.json").exists()) if g.exists() else []


def ensure(repo: Repo, project_id: str) -> str:
    if repo.get("meta", project_id, "meta") is None:
        w = generated_dir() / project_id
        if not (w / "project.json").exists():
            raise KeyError(f"unknown project {project_id}: no world at {w.name} and nothing in state")
        ST.init_project(w, repo)
    return project_id


def config(profile: str = "fast", seed: int = 0) -> RUN.PipelineConfig:
    """full (10k scenarios) | fast (replay and UI) | tiny (tests and smoke checks)."""
    if profile == "full":
        return RUN.PipelineConfig(seed=seed)
    if profile == "tiny":
        return RUN.PipelineConfig(seed=seed, n_scenarios=600, shapley_scenarios=300, shapley_permutations=10,
                                  planner={"greedy_scenarios": 400, "milp_scenarios": 60, "oos_scenarios": 600,
                                           "milp_time_limit_s": 10}, chases=False)
    return RUN.PipelineConfig.fast(seed)


def latest(repo: Repo, project_id: str) -> PipelineResult | None:
    meta = repo.get("meta", project_id, "meta") or {}
    rid = meta.get("last_run_id")
    body = repo.get("runs", project_id, rid) if rid else None
    return PipelineResult.model_validate(body) if body else None


def latest_or_run(repo: Repo, project_id: str, profile: str = "fast") -> PipelineResult:
    ensure(repo, project_id)
    return latest(repo, project_id) or RUN.run_pipeline(project_id, repo=repo, config=config(profile)).result


def runs_in_order(repo: Repo, project_id: str) -> list[dict]:
    """Stored runs (with their distribution snapshot when present), oldest write first."""
    rows = repo.query("SELECT entity_id, body, updated_at FROM entities WHERE kind='runs' AND project_id=? "
                      "ORDER BY updated_at, entity_id", (project_id,))
    import orjson
    return [{"run": orjson.loads(r["body"]), "written_at": r["updated_at"],
             "snapshot": repo.get("snapshots", project_id, r["entity_id"])} for r in rows]


def add_document(repo: Repo, project_id: str, text: str, *, sender: str | None = None, subject: str | None = None,
                 received_at: datetime | None = None, kind: str = "EMAIL") -> str:
    st = ST.load(repo, project_id)
    rec = received_at or datetime.combine(st.project.as_of, time(12, 0))
    doc_id = "doc_in_" + sha256_of({"t": text, "s": sender, "r": rec.isoformat()})[:10]
    doc = Document(doc_id=doc_id, kind=kind, received_at=rec, sender=sender, subject=subject, text=text,
                   source_path=f"ingested/{doc_id}.txt", is_synthetic=True)
    if repo.get("documents", project_id, doc_id) is None:
        repo.put("documents", project_id, doc_id, {**doc.model_dump(mode="json"), "_status": "PENDING"})
    return doc_id


def ingest_document(repo: Repo, project_id: str, text: str, *, sender: str | None = None,
                    subject: str | None = None, received_at: datetime | None = None, kind: str = "EMAIL",
                    profile: str = "fast") -> Envelope:
    """Add a pasted document, re-run, and report what changed (new events, P(on time), E[cost], moved items)."""
    ensure(repo, project_id)
    cfg = config(profile)
    before = RUN.run_pipeline(project_id, repo=repo, config=cfg).result   # refresh so the diff is this doc only
    doc_id = add_document(repo, project_id, text, sender=sender, subject=subject, received_at=received_at, kind=kind)
    after_env = RUN.run_pipeline(project_id, repo=repo, config=cfg)
    after = after_env.result
    new_events = [e for e in repo.list("promise_events", project_id) if e["doc_id"] == doc_id]
    arr0 = {r.item_id: r.expected_arrival for r in before.risk.item_risk}
    moved = [{"item_id": r.item_id, "before": str(arr0.get(r.item_id)), "after": str(r.expected_arrival),
              "days": (r.expected_arrival - arr0[r.item_id]).days}
             for r in after.risk.item_risk if arr0.get(r.item_id) and r.expected_arrival != arr0[r.item_id]]
    moved.sort(key=lambda m: -abs(m["days"]))
    out: dict[str, Any] = {
        "doc_id": doc_id, "new_events": new_events,
        "p_on_time": {"before": before.risk.p_on_time, "after": after.risk.p_on_time},
        "expected_delay_cost": {"before": before.risk.expected_delay_cost, "after": after.risk.expected_delay_cost},
        "items_moved": moved[:10], "plan": after.plan.model_dump(mode="json") if after.plan else None,
        "run_id": after.run_id}
    reasons = [] if new_events else ["no verified commitment found in the document; a person should read it"]
    return make_envelope("suite", "ingest_document", after.as_of, out, after_env.confidence,
                         [prov.doc(doc_id, note="ingested by request")] + after_env.provenance, 0.0,
                         extra_human_reasons=reasons + ([after_env.human_reason] if after_env.needs_human else []),
                         warnings=after_env.warnings)


def resolve_review_task(repo: Repo, project_id: str, task_id: str, resolution: str, resolver: str,
                        dismiss: bool = False, item_id: str | None = None) -> ReviewTask:
    """Record a person's decision on a review task. For a link question, `item_id` relinks the event to the item
    the person picked (the next run uses it; the event keeps a HUMAN provenance entry)."""
    t = repo.get("review_tasks", project_id, task_id, ReviewTask)
    if t is None:
        raise KeyError(f"unknown task {task_id}")
    t = t.model_copy(update={"status": "DISMISSED" if dismiss else "RESOLVED"})
    with repo.transaction():
        if item_id and not dismiss:
            items = {i["item_id"]: i for i in repo.list("items", project_id)}
            if item_id not in items:
                raise KeyError(f"unknown item {item_id}")
            for ref in t.refs:
                ev = repo.get("promise_events", project_id, ref)
                if ev is None:
                    continue
                ev.update(item_id=item_id, vendor_id=items[item_id].get("vendor_id") or ev.get("vendor_id"),
                          flags=[f for f in ev.get("flags", []) if f != "AMBIGUOUS_LINK"])
                ev["provenance"] = ev.get("provenance", []) + [prov.human(resolver, note=(
                    f"link set to {item_id} by {resolver}: {resolution}")).model_dump(mode="json")]
                repo.put("promise_events", project_id, ref, ev)
        repo.put("review_tasks", project_id, task_id, t)
        repo.put("review_resolutions", project_id, task_id, {"task_id": task_id, "resolution": resolution,
                                                            "resolver": resolver, "item_id": item_id,
                                                            "dismissed": dismiss})
    return t
