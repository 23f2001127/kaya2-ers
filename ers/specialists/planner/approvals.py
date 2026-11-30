"""Human approval of spending / irreversible actions (T3.5.6, MD §7.5.5).

Any action with cost > 0 or reversible = False is PENDING_APPROVAL with a deterministic approval_id.
`approve_action` records the decision once per idempotency key; an approved action becomes COMMITTED in state and
later runs include its effect. Repeating an approval does nothing: no action is ever committed twice.
"""

from __future__ import annotations

from datetime import UTC, datetime

from ers.common.io import sha256_of
from ers.schema import Action, ApprovalRecord
from ers.state.repo import Repo

PENDING_KIND = "recommendations"
COMMITTED_KIND = "commitments"


def requires_approval(a: Action) -> bool:
    return a.cost > 0 or not a.reversible


def approval_id(project_id: str, plan_key: str, action_id: str) -> str:
    return "apr_" + sha256_of({"p": project_id, "plan": plan_key, "a": action_id})[:12]


def register_pending(repo: Repo, project_id: str, approvals: dict[str, Action], plan_key: str) -> None:
    for apr, a in approvals.items():
        if repo.get(PENDING_KIND, project_id, apr) is None:
            repo.put(PENDING_KIND, project_id, apr, {"approval_id": apr, "plan_key": plan_key, "status":
                                                     "PENDING_APPROVAL", "action": a.model_dump(mode="json")})


def approve(repo: Repo, project_id: str, approval_id_: str, approver: str, decision: str, idempotency_key: str
            ) -> tuple[ApprovalRecord, Action | None]:
    pending = repo.get(PENDING_KIND, project_id, approval_id_)
    if pending is None:
        raise KeyError(f"unknown approval_id {approval_id_}")
    action = Action.model_validate(pending["action"])
    rec = ApprovalRecord(approval_id=approval_id_, action_id=action.action_id, approver=approver,
                         decision="APPROVE" if decision.upper().startswith("APPROVE") else "REJECT",
                         ts=datetime.now(UTC), idempotency_key=idempotency_key)
    inserted, stored = repo.record_approval(project_id, idempotency_key, approval_id_, action.action_id, rec)
    rec = ApprovalRecord.model_validate_json(stored)
    if not inserted:
        return rec.model_copy(update={"replayed": True}), None
    status = "COMMITTED" if rec.decision == "APPROVE" else "REJECTED"
    pending["status"] = status
    repo.put(PENDING_KIND, project_id, approval_id_, pending)
    if rec.decision == "APPROVE" and repo.get(COMMITTED_KIND, project_id, action.action_id) is None:
        repo.put(COMMITTED_KIND, project_id, action.action_id, {"action": action.model_dump(mode="json"),
                                                                 "approval_id": approval_id_, "approver": approver})
        return rec, action
    return rec, None


def committed_actions(repo: Repo, project_id: str) -> list[Action]:
    return [Action.model_validate(d["action"]) for d in repo.list(COMMITTED_KIND, project_id)]
