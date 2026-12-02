"""Provenance, confidence and the response envelope every tool returns (MD §6.2, §6.6)."""

from __future__ import annotations

from datetime import date
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SpecialistName = Literal["extractor", "forecaster", "reliability", "simulator", "planner", "award", "suite"]


class ERSModel(BaseModel):
    """Base for all schema models: forbid unknown fields so producers and consumers stay in lock-step."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class Provenance(ERSModel):
    source_type: Literal["DOCUMENT", "RECORDING", "DATASET_ROW", "BENCHMARK", "WEBSITE", "MODEL", "INPUT", "HUMAN"]
    ref: str = Field(min_length=1, description="doc_id / dataset path / URL / model name+version / approval id")
    locator: str | None = Field(None, description='"line 14", "chars 220-268", "row 1832", "00:01:12", "p.3"')
    quote: str | None = None
    note: str | None = None


class Confidence(ERSModel):
    score: float = Field(ge=0.0, le=1.0, description="probability this answer is decision-grade")
    basis: str
    components: dict[str, float] = Field(default_factory=dict)


class LLMUsage(ERSModel):
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    est_cost_usd: float = 0.0


def require_provenance(provs: list[Provenance], owner: str) -> list[Provenance]:
    if not provs:
        raise ValueError(f"{owner}.provenance must be non-empty (golden rule 2)")
    return provs


class HasProvenance(ERSModel):
    """Mixin: a non-empty `provenance` list is mandatory (MD §8.1)."""

    provenance: list[Provenance]

    @field_validator("provenance")
    @classmethod
    def _non_empty(cls, v: list[Provenance]) -> list[Provenance]:
        return require_provenance(v, cls.__name__)


T = TypeVar("T")


class Envelope(ERSModel, Generic[T]):
    specialist: SpecialistName
    tool: str
    version: str
    request_id: str
    as_of: date
    result: T
    confidence: Confidence
    provenance: list[Provenance]
    needs_human: bool
    human_reason: str | None = None
    warnings: list[str] = Field(default_factory=list)
    timing_ms: int = 0
    llm_usage: LLMUsage | None = None
    seed: int | None = None

    @model_validator(mode="after")
    def _check(self) -> Envelope[T]:
        require_provenance(self.provenance, "Envelope")
        if self.needs_human and not self.human_reason:
            raise ValueError("Envelope.needs_human=True requires a human_reason")
        return self
