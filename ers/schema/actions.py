"""Actions, plans, chases, bids, awards, approvals (MD §6.7, §7.5, §7.6)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import Field, model_validator

from ers.schema.core import Stage
from ers.schema.envelope import ERSModel, HasProvenance, Provenance
from ers.schema.evidence import ReviewTask
from ers.schema.risk import EnergizationRisk

ActionKind = Literal["EXPEDITE", "AIR_FREIGHT", "ALT_SOURCE", "RESEQUENCE", "TEMP_POWER", "CHASE"]
ActionStatus = Literal["PROPOSED", "PENDING_APPROVAL", "APPROVED", "REJECTED", "COMMITTED"]


class Action(ERSModel):
    """An INPUT catalog offer. The optimizer chooses among these; it never invents one."""

    action_id: str
    kind: ActionKind
    item_id: str | None = None
    stage: Stage | None = None
    cost: float = Field(ge=0)
    effect: dict[str, Any] = Field(default_factory=dict)
    reversible: bool = True
    source: Provenance
    exclusive_group: str | None = None
    description: str | None = None


class ProposedAction(HasProvenance):
    action_id: str
    kind: ActionKind | None = None
    item_id: str | None = None
    cost: float = 0.0
    status: ActionStatus
    marginal_benefit: float
    days_gained_p50: float
    requires_approval: bool
    approval_id: str | None = None
    rationale: str


class RecoveryPlan(ERSModel):
    chosen: list[ProposedAction] = Field(default_factory=list)
    total_cost: float = 0.0
    expected_cost_before: float
    expected_cost_after: float
    p_on_time_before: float
    p_on_time_after: float
    p_beats_runner_up: float
    runner_up: list[str] = Field(default_factory=list)
    solver: Literal["greedy", "milp_saa", "enumeration"]
    solver_status: str = "optimal"
    greedy_action_ids: list[str] = Field(default_factory=list)
    oos_scenarios: int = 0


class ChaseItem(HasProvenance):
    vendor_id: str
    item_id: str
    stage: Stage | None = None
    question: str
    evoi: float
    evoi_ci95: tuple[float, float]
    why: str


class Bid(ERSModel):
    bid_id: str
    vendor_id: str
    price: float = Field(gt=0)
    quoted_lead_time_days: float | None = None
    quoted_date: date | None = None
    quoted_at: date | None = None
    validity: date | None = None
    source: Provenance

    @model_validator(mode="after")
    def _one_quote(self) -> Bid:
        if (self.quoted_lead_time_days is None) == (self.quoted_date is None):
            raise ValueError("Bid needs exactly one of quoted_lead_time_days or quoted_date")
        return self


class AwardRanking(ERSModel):
    bid_id: str
    vendor_id: str
    price: float
    exp_delay_cost: float
    cvar90: float
    trc: float
    p_best: float
    p_on_time: float | None = None
    vendor_label: str | None = None


class AwardRecommendation(HasProvenance):
    package_item_id: str
    recommended_bid_id: str
    ranking: list[AwardRanking]
    reasons: list[str]
    risk_aversion: float = 0.0


class ApprovalRecord(ERSModel):
    approval_id: str
    action_id: str
    approver: str
    decision: Literal["APPROVE", "REJECT"]
    ts: datetime
    idempotency_key: str
    replayed: bool = False


class PipelineResult(ERSModel):
    run_id: str
    project_id: str
    as_of: date
    risk: EnergizationRisk
    plan: RecoveryPlan | None = None
    chases: list[ChaseItem] = Field(default_factory=list)
    review_tasks: list[ReviewTask] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class StatusSummary(ERSModel):
    project_id: str
    as_of: date
    last_run_id: str | None = None
    p_on_time: float | None = None
    expected_delay_cost: float | None = None
    open_review_tasks: int = 0
    pending_approvals: int = 0
    committed_actions: list[str] = Field(default_factory=list)
    processed_events: int = 0
    last_event_ts: datetime | None = None
