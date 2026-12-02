"""Core entities: project, vendors, items, schedule (MD §6.1, §6.3)."""

from __future__ import annotations

import re
from datetime import date
from enum import StrEnum
from typing import Literal

from pydantic import Field, field_validator, model_validator

from ers.schema.dist import DurationDistribution
from ers.schema.envelope import ERSModel

# Model / part-number pattern (golden rule 5). Item descriptions must be generic specs.
MODEL_NUMBER_RE = re.compile(r"\b[A-Z]{1,4}-?\d{3,}[A-Z0-9-]*\b")
SYNTHETIC_SUFFIX = "(synthetic)"


class EquipmentCategory(StrEnum):
    MV_SWITCHGEAR = "MV_SWITCHGEAR"
    LV_SWITCHBOARD = "LV_SWITCHBOARD"
    POWER_TRANSFORMER = "POWER_TRANSFORMER"
    UNIT_SUB_TRANSFORMER = "UNIT_SUB_TRANSFORMER"
    GENERATOR = "GENERATOR"
    UPS = "UPS"
    CHILLER = "CHILLER"
    BUSWAY = "BUSWAY"
    PDU = "PDU"


class Stage(StrEnum):
    SUBMITTAL_PREP = "SUBMITTAL_PREP"
    SUBMITTAL_REVIEW = "SUBMITTAL_REVIEW"
    RELEASE = "RELEASE"
    FABRICATION = "FABRICATION"
    FAT = "FAT"
    SHIPPING = "SHIPPING"
    ON_SITE = "ON_SITE"


STAGE_ORDER: tuple[Stage, ...] = tuple(Stage)
# Stages that are milestones (zero duration by definition).
MILESTONE_STAGES: frozenset[Stage] = frozenset({Stage.RELEASE, Stage.ON_SITE})
# Stages that carry a duration in the chain SUBMITTAL_PREP … SHIPPING.
DURATION_STAGES: tuple[Stage, ...] = tuple(s for s in STAGE_ORDER if s not in MILESTONE_STAGES)


class Project(ERSModel):
    project_id: str
    name: str
    as_of: date
    target_energization: date
    delay_cost_per_day: float = Field(gt=0)
    recovery_budget: float = Field(ge=0)
    currency: str = "USD"
    halls: list[str]
    energization_scope: str
    is_synthetic: bool = True


class Vendor(ERSModel):
    vendor_id: str
    display_name: str
    categories: list[EquipmentCategory]
    factories: list[str]
    is_synthetic: bool = True

    @model_validator(mode="after")
    def _synthetic_name(self) -> Vendor:
        if self.is_synthetic and not self.display_name.endswith(SYNTHETIC_SUFFIX):
            raise ValueError(f"synthetic vendor name must end with '{SYNTHETIC_SUFFIX}': {self.display_name!r}")
        return self


class StageRecord(ERSModel):
    stage: Stage
    status: Literal["NOT_STARTED", "IN_PROGRESS", "COMPLETE"]
    actual_start: date | None = None
    actual_finish: date | None = None
    planned_finish: date | None = None

    @model_validator(mode="after")
    def _consistent(self) -> StageRecord:
        if self.status == "COMPLETE" and self.actual_finish is None:
            raise ValueError(f"{self.stage}: COMPLETE requires actual_finish")
        if self.status == "IN_PROGRESS" and self.actual_start is None:
            raise ValueError(f"{self.stage}: IN_PROGRESS requires actual_start")
        if self.actual_start and self.actual_finish and self.actual_finish < self.actual_start:
            raise ValueError(f"{self.stage}: actual_finish before actual_start")
        return self


class Item(ERSModel):
    item_id: str
    category: EquipmentCategory
    description: str
    attributes: dict[str, str | float | bool] = Field(default_factory=dict)
    vendor_id: str | None = None
    po_id: str | None = None
    po_line: str | None = None
    roj_date: date
    stages: list[StageRecord] = Field(default_factory=list)
    install_activity_id: str

    @field_validator("description")
    @classmethod
    def _no_model_numbers(cls, v: str) -> str:
        m = MODEL_NUMBER_RE.search(v)
        if m:
            raise ValueError(f"Item.description looks like it contains a model/part number: {m.group(0)!r}")
        return v

    @field_validator("stages")
    @classmethod
    def _stage_order(cls, v: list[StageRecord]) -> list[StageRecord]:
        idx = [STAGE_ORDER.index(r.stage) for r in v]
        if idx != sorted(idx) or len(set(idx)) != len(idx):
            raise ValueError("Item.stages must be unique and in chain order")
        return v

    def stage_record(self, stage: Stage) -> StageRecord | None:
        return next((r for r in self.stages if r.stage == stage), None)


class Activity(ERSModel):
    activity_id: str
    name: str
    kind: Literal["CONSTRUCTION", "INSTALL", "COMMISSION", "MILESTONE", "EXTERNAL"]
    duration: DurationDistribution
    predecessors: list[str] = Field(default_factory=list, description='activity ids, or "item:<item_id>:ON_SITE"')
    earliest_start: date | None = None
    item_id: str | None = None
    hall: str | None = None
