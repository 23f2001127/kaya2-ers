"""Documents, promise events, extraction results (MD §6.5, §7.1)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import Field, model_validator

from ers.schema.core import Stage
from ers.schema.envelope import Confidence, ERSModel, HasProvenance

DateResolution = Literal["EXPLICIT", "RELATIVE_RESOLVED", "VAGUE_RESOLVED", "UNRESOLVED"]
EventFlag = Literal["AMBIGUOUS_DATE", "AMBIGUOUS_LINK", "CONFLICT", "CONDITIONAL", "RETRACTION"]
LinkMethod = Literal["EXACT_TAG", "PO_LINE", "FUZZY_DESCRIPTION", "VENDOR_CONTEXT", "THREAD_CONTEXT"]


class Document(ERSModel):
    doc_id: str
    kind: Literal["EMAIL", "CALL_TRANSCRIPT", "VENDOR_LETTER", "PO_TABLE", "SCHEDULE_EXPORT", "AUDIO"]
    received_at: datetime
    sender: str | None = None
    subject: str | None = None
    text: str
    source_path: str
    thread_id: str | None = None
    is_synthetic: bool = True


class LinkResult(ERSModel):
    candidates: list[tuple[str, float]] = Field(default_factory=list)
    method: list[LinkMethod] = Field(default_factory=list)
    link_confidence: float = Field(0.0, ge=0.0, le=1.0)


class PromiseEvent(HasProvenance):
    event_id: str
    doc_id: str
    item_id: str | None
    vendor_id: str | None
    stage: Stage
    event_type: Literal["PROMISE", "STATUS"] = "PROMISE"
    promised_date: date | None
    stated_at: date
    horizon_days: float | None
    date_resolution: DateResolution
    date_text: str | None = None
    raw_quote: str = Field(min_length=1)
    quote_span: tuple[int, int]
    link: LinkResult
    flags: list[EventFlag] = Field(default_factory=list)
    confidence: Confidence

    @model_validator(mode="after")
    def _check(self) -> PromiseEvent:
        a, b = self.quote_span
        if not (0 <= a < b):
            raise ValueError("quote_span must be a non-empty (start, end) char range")
        if self.promised_date is not None and self.horizon_days is None:
            raise ValueError("horizon_days is required when promised_date is set")
        return self


class RejectedExtraction(ERSModel):
    doc_id: str
    reason: Literal[
        "REJECTED_UNVERIFIED_QUOTE", "REJECTED_BAD_DATE", "REJECTED_PAST_COMMITMENT", "EXTRACTION_FAILED", "REFUSAL"
    ]
    detail: str
    raw_quote: str | None = None


class ReviewTask(ERSModel):
    task_id: str
    kind: Literal[
        "AMBIGUOUS_LINK", "AMBIGUOUS_DATE", "CONFLICT", "LOW_CONFIDENCE", "EXTRACTION_FAILED",
        "FORECAST_OOD", "PROMISE_DISAGREEMENT", "APPROVAL", "CLOSE_CALL", "AWARD_REVIEW", "OTHER",
    ]
    reason: str
    refs: list[str] = Field(default_factory=list)
    created_at: datetime
    status: Literal["OPEN", "RESOLVED", "DISMISSED"] = "OPEN"
    specialist: str | None = None


class ExtractionResult(ERSModel):
    events: list[PromiseEvent] = Field(default_factory=list)
    review_tasks: list[ReviewTask] = Field(default_factory=list)
    rejected: list[RejectedExtraction] = Field(default_factory=list)
