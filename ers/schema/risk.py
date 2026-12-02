"""Beliefs, forecasts, reliability and energization risk (MD §6.7, §7.2–§7.4)."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import Field

from ers.schema.core import Stage, StageRecord
from ers.schema.dist import CalibrationInfo, DateDistribution, DurationDistribution
from ers.schema.envelope import ERSModel, HasProvenance, Provenance

BeliefSource = Literal["ACTUAL", "FORECASTER", "RELIABILITY", "FUSED", "INPUT"]
ReliabilityLabel = Literal["RELIABLE", "OPTIMISTIC", "PADDED", "UNCERTAIN", "INSUFFICIENT_DATA"]


# --- S2 forecaster -----------------------------------------------------------------------------------
class DriverEffect(ERSModel):
    feature: str
    multiplier: float
    note: str
    provenance: list[Provenance] = Field(default_factory=list)


class DriverBreakdown(ERSModel):
    stage: Stage = Stage.FABRICATION
    baseline_days: float
    effects: list[DriverEffect] = Field(default_factory=list)


class ItemForecast(ERSModel):
    item_id: str
    stages: dict[Stage, DurationDistribution]
    drivers: DriverBreakdown
    data_sufficiency: dict[str, float | int | str] = Field(default_factory=dict)


class OrderByResult(HasProvenance):
    item_id: str
    confidence_level: float = Field(gt=0, lt=1)
    roj_date: date
    order_by: date
    chain: DurationDistribution


class FitReport(HasProvenance):
    fit_id: str
    n_train: int
    n_calib: int
    n_test: int
    calibration: dict[str, CalibrationInfo] = Field(default_factory=dict)
    test_coverage: dict[str, float] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


# --- S3 reliability ----------------------------------------------------------------------------------
class RevisionMomentum(ERSModel):
    n_revisions: int = 0
    mean_normalized_revision: float | None = None
    t_stat: float | None = None
    lag1_autocorr: float | None = None
    p_slip_after_slip: float | None = None
    max_consecutive_slips: int = 0


class VendorReliability(HasProvenance):
    vendor_id: str
    n_obs: int
    n_eff: float
    bias_mean: float
    bias_ci90: tuple[float, float]
    bias_sd: float
    sigma_mean: float
    pis: float = Field(ge=0, le=1)
    p_optimistic: float = Field(ge=0, le=1)
    p_padded: float = Field(ge=0, le=1)
    label: ReliabilityLabel
    momentum: RevisionMomentum = Field(default_factory=RevisionMomentum)
    posterior: dict[str, float] = Field(default_factory=dict, description="NIG params: m, Lambda, a, b, m0, kappa0")
    summary: str


# --- beliefs -----------------------------------------------------------------------------------------
class StageBelief(ERSModel):
    stage: Stage
    duration: DurationDistribution | None = None
    finish_date: DateDistribution | None = None
    sources: list[BeliefSource]
    disagreement_z: float | None = None


class ItemBelief(HasProvenance):
    item_id: str
    completed: list[StageRecord] = Field(default_factory=list)
    remaining: list[StageBelief] = Field(default_factory=list)
    correlation_factors: dict[str, float] = Field(default_factory=dict)
    confidence: float = Field(1.0, ge=0, le=1)


# --- S4 simulator ------------------------------------------------------------------------------------
class ItemRisk(HasProvenance):
    item_id: str
    shapley_cost: float
    shapley_ci95: tuple[float, float]
    criticality_index: float = Field(ge=0, le=1)
    cruciality: float
    p_late_vs_roj: float = Field(ge=0, le=1)
    expected_arrival: date | None = None


class EnergizationRisk(ERSModel):
    target: date
    p_on_time: float = Field(ge=0, le=1)
    quantile_dates: dict[str, date]
    expected_delay_days: float
    expected_delay_cost: float
    cvar90_delay_cost: float
    plan_delay_cost: float = 0.0
    mc_standard_errors: dict[str, float] = Field(default_factory=dict)
    item_risk: list[ItemRisk] = Field(default_factory=list)
    correlation_mode: Literal["independent", "copula"]
    n_scenarios: int
    seed: int | None = None
