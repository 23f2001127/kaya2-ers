"""Event replayer (T4.3, MD §8.5): feeds `events/stream.jsonl` in timestamp order.

Each event is applied and marked processed in ONE transaction (crash-safe and idempotent: a processed event is
never applied twice). After each simulated day (or week) with changes, `run_pipeline` runs as of that day.
On restart the replayer skips processed events and resumes from the first unprocessed one.

    DOC_ARRIVED      the document becomes visible and is queued for S1
    STAGE_COMPLETED  the item's stage record is completed (actuals), the next stage starts
    TOOL_FAILURE     S1 fails once for that document (simulated outage); retried on the next run
    DOC_MISSING      an expected vendor update did not arrive → review task
"""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from ers.common.io import read_jsonl, sha256_of
from ers.pipeline import state as ST
from ers.pipeline.run import PipelineConfig, run_pipeline
from ers.schema import Item, ReviewTask
from ers.specialists.planner import approvals as AP
from ers.state.repo import Repo


@dataclass
class ReplayReport:
    project_id: str
    processed: int = 0
    skipped: int = 0
    runs: list[str] = field(default_factory=list)
    as_of: str | None = None
    approvals: int = 0


def _period_end(d: date, step: str) -> date:
    if step == "week":
        return d + timedelta(days=(4 - d.weekday()) % 7)   # Friday of that week
    return d


def apply_event(repo: Repo, pid: str, ev: dict, future_docs: dict[str, dict]) -> None:
    kind, p = ev["kind"], ev["payload"]
    if kind == "DOC_ARRIVED":
        d = future_docs[p["doc_id"]]
        if repo.get("documents", pid, d["doc_id"]) is None:
            repo.put("documents", pid, d["doc_id"], {**d, "_status": "PENDING"})
    elif kind == "STAGE_COMPLETED":
        it = repo.get("items", pid, p["item_id"], Item)
        if it is not None:
            repo.put("items", pid, it.item_id, ST.complete_stage(it, p["stage"], date.fromisoformat(p["actual_finish"])))
    elif kind == "TOOL_FAILURE":
        meta = repo.get("meta", pid, "meta")
        meta["fail_once"] = sorted(set(meta.get("fail_once", [])) | {p["doc_id"]})
        repo.put("meta", pid, "meta", meta)
    elif kind == "DOC_MISSING":
        t = ReviewTask(task_id="rt_" + sha256_of({"missing": ev["event_id"]})[:12], kind="OTHER",
                       reason=f"{p.get('note', 'expected update missing')}: {p['item_id']} {p['stage']} "
                              f"(expected by {p['expected_by']})",
                       refs=[p["item_id"], p.get("vendor_id") or ""], created_at=datetime.fromisoformat(ev["ts"]),
                       specialist="suite")
        if repo.get("review_tasks", pid, t.task_id) is None:
            repo.put("review_tasks", pid, t.task_id, t)


def _set_as_of(repo: Repo, pid: str, d: date) -> None:
    meta = repo.get("meta", pid, "meta")
    if date.fromisoformat(meta["as_of"]) < d:
        meta["as_of"] = d.isoformat()
        repo.put("meta", pid, "meta", meta)


def auto_approve_first(repo: Repo, pid: str) -> int:
    """Test/demo policy: approve the first pending recommendation (idempotency key = approval id)."""
    n = 0
    for rec in repo.list(AP.PENDING_KIND, pid):
        if rec.get("status") == "PENDING_APPROVAL":
            with repo.transaction():
                _, committed = AP.approve(repo, pid, rec["approval_id"], "auto-policy", "APPROVE",
                                          f"auto:{rec['approval_id']}")
            n += committed is not None
            break
    return n


def replay(world, repo: Repo, *, until: date | None = None, step: str = "day", config: PipelineConfig | None = None,
           llm=None, auto_approve: bool = False, kill_after: int | None = None,
           on_run: Callable | None = None) -> ReplayReport:
    pid = ST.init_project(world, repo)
    st = ST.load(repo, pid)
    w = st.world
    cfg = config or PipelineConfig.fast()
    stream = sorted(read_jsonl(w / "events" / "stream.jsonl"), key=lambda e: (e["ts"], e["event_id"]))
    future_docs = {d["doc_id"]: d for d in read_jsonl(w / "events" / "documents.jsonl")}
    rep = ReplayReport(pid)

    def run_as_of() -> date | None:
        v = repo.get("meta", pid, "meta").get("run_as_of")
        return date.fromisoformat(v) if v else None

    def run_at(d: date) -> None:
        with repo.transaction():
            _set_as_of(repo, pid, d)
        env = run_pipeline(pid, repo=repo, config=cfg, llm=llm)
        rep.runs.append(env.result.run_id)
        if auto_approve:
            rep.approvals += auto_approve_first(repo, pid)
        if on_run:
            on_run(env)
        with repo.transaction():   # the period is done only after its run (and approvals) are stored
            meta = repo.get("meta", pid, "meta")
            meta["run_as_of"] = d.isoformat()
            repo.put("meta", pid, "meta", meta)

    start = date.fromisoformat(st.meta["initial_as_of"])
    if run_as_of() is None:
        run_at(start)                                        # baseline run at the initial as_of
    period: date | None = None
    had_events = False
    applied = 0

    def close(p: date) -> None:
        ra = run_as_of()
        if had_events and (ra is None or ra < p):
            run_at(p)

    for ev in stream:
        d = datetime.fromisoformat(ev["ts"]).date()
        if until and d > until:
            break
        pe = _period_end(d, step)
        if period is not None and pe > period:
            close(period)
            had_events = False
        period = pe
        had_events = True
        key = f"replay:{ev['event_id']}"
        if repo.seen(key):
            rep.skipped += 1
            continue
        with repo.transaction():
            apply_event(repo, pid, ev, future_docs)
            meta = repo.get("meta", pid, "meta")
            meta["cursor"] = ev["event_id"]
            repo.put("meta", pid, "meta", meta)
            repo.once(key, pid, note=ev["kind"])
        rep.processed += 1
        applied += 1
        if kill_after is not None and applied >= kill_after:
            os._exit(3)  # simulated crash (resilience test)
    if period is not None:
        close(min(period, until) if until else period)
    rep.as_of = ST.load(repo, pid).meta["as_of"]
    return rep
