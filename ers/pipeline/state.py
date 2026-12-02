"""Project state in the store: load a generated world's visible files once, read/write the live picture.

Entities per project: projects, items, activities, vendors, actions (catalog), documents, promise_events,
review_tasks, vendor_posteriors, runs, recommendations (pending approvals), commitments, meta.
Only visible files are read here; `_truth/` is never touched (the IO guard would refuse anyway).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from ers.common.io import read_json, read_jsonl, sha256_of
from ers.schema import (
    Action,
    Activity,
    Document,
    Item,
    Project,
    PromiseEvent,
    ReviewTask,
    StageRecord,
    Vendor,
)
from ers.schema.core import STAGE_ORDER
from ers.state.repo import Repo


@dataclass
class ProjectState:
    project: Project
    items: list[Item]
    activities: list[Activity]
    vendors: list[Vendor]
    catalog: list[Action]
    documents: list[Document]
    events: list[PromiseEvent]
    review_tasks: list[ReviewTask]
    committed: list[Action]
    meta: dict

    @property
    def world(self) -> Path:
        return Path(self.meta["world"])


def init_project(world: str | Path, repo: Repo) -> str:
    """Load the visible world into state (idempotent). Returns the project id."""
    w = Path(world)
    project = Project.model_validate(read_json(w / "project.json"))
    pid = project.project_id
    if repo.get("meta", pid, "meta") is not None:
        return pid
    with repo.transaction():
        if repo.get("meta", pid, "meta") is not None:   # another thread loaded it meanwhile
            return pid
        repo.put("projects", pid, pid, project)
        for it in read_json(w / "items.json"):
            repo.put("items", pid, it["item_id"], it)
        for a in read_json(w / "activities.json"):
            repo.put("activities", pid, a["activity_id"], a)
        for v in read_json(w / "vendors.json"):
            repo.put("vendors", pid, v["vendor_id"], v)
        for a in read_json(w / "catalog" / "actions.json"):
            repo.put("actions", pid, a["action_id"], a)
        for d in read_jsonl(w / "documents" / "documents.jsonl"):
            repo.put("documents", pid, d["doc_id"], {**d, "_status": "PENDING"})
        bids = read_json(w / "catalog" / "bids.json") if (w / "catalog" / "bids.json").exists() else {}
        repo.put("meta", pid, "meta", {"world": str(w.resolve()), "as_of": project.as_of.isoformat(),
                                       "initial_as_of": project.as_of.isoformat(), "fail_once": [],
                                       "cursor": None, "package": {k: v for k, v in bids.items() if k != "bids"}})
    return pid


def load(repo: Repo, project_id: str) -> ProjectState:
    meta = repo.get("meta", project_id, "meta")
    if meta is None:
        raise KeyError(f"project {project_id} is not initialized")
    project = repo.get("projects", project_id, project_id, Project)
    project = project.model_copy(update={"as_of": date.fromisoformat(meta["as_of"])})
    docs = [Document.model_validate({k: v for k, v in d.items() if not k.startswith("_")})
            for d in repo.list("documents", project_id)]
    from ers.specialists.planner.approvals import committed_actions
    return ProjectState(
        project=project, items=repo.list("items", project_id, Item), activities=repo.list("activities", project_id,
                                                                                          Activity),
        vendors=repo.list("vendors", project_id, Vendor), catalog=repo.list("actions", project_id, Action),
        documents=docs, events=repo.list("promise_events", project_id, PromiseEvent),
        review_tasks=repo.list("review_tasks", project_id, ReviewTask),
        committed=committed_actions(repo, project_id), meta=meta)


def pending_documents(repo: Repo, project_id: str) -> list[Document]:
    out = []
    for d in repo.list("documents", project_id):
        if d.get("_status") == "PENDING":
            out.append(Document.model_validate({k: v for k, v in d.items() if not k.startswith("_")}))
    return sorted(out, key=lambda x: (x.received_at, x.doc_id))


def complete_stage(item: Item, stage: str, finish: date) -> Item:
    """Mark `stage` (and any earlier open stage) complete at `finish`; the next stage starts then."""
    order = [s.value for s in STAGE_ORDER]
    k = order.index(stage)
    recs = {r.stage.value: r for r in item.stages}
    new = []
    for i, s in enumerate(order):
        r = recs.get(s)
        if r is None:
            continue
        if i <= k and r.status != "COMPLETE":
            start = r.actual_start or (finish if s in ("RELEASE", "ON_SITE") else finish)
            r = r.model_copy(update={"status": "COMPLETE", "actual_start": min(start, finish), "actual_finish": finish})
        elif i == k + 1 and r.status == "NOT_STARTED":
            r = r.model_copy(update={"status": "IN_PROGRESS", "actual_start": finish})
        new.append(r)
    # milestones (zero duration) right after a completed stage complete at once
    out: list[StageRecord] = []
    for i, r in enumerate(new):
        if r.stage.value in ("RELEASE",) and r.status == "IN_PROGRESS":
            r = r.model_copy(update={"status": "COMPLETE", "actual_finish": r.actual_start})
            if i + 1 < len(new) and new[i + 1].status == "NOT_STARTED":
                new[i + 1] = new[i + 1].model_copy(update={"status": "IN_PROGRESS", "actual_start": r.actual_finish})
        out.append(r)
    return item.model_copy(update={"stages": out})


def state_hash(repo: Repo, project_id: str) -> str:
    """Deterministic fingerprint of a project's state (timestamps of writes excluded)."""
    with repo.transaction():   # one consistent snapshot
        rows = repo.query("SELECT kind, entity_id, body FROM entities WHERE project_id=? ORDER BY kind, entity_id",
                          (project_id,))
        apr = repo.query("SELECT approval_id, action_id, idempotency_key FROM approvals WHERE project_id=? "
                         "ORDER BY idempotency_key", (project_id,))
        keys = repo.query("SELECT key FROM processed_events WHERE project_id=? ORDER BY key", (project_id,))
    return sha256_of({"e": [(r["kind"], r["entity_id"], r["body"]) for r in rows],
                      "a": [tuple(r) for r in apr], "k": [r["key"] for r in keys]})
