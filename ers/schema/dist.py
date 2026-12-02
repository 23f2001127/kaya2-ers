"""Distributions: the shared probabilistic currency (MD §6.4)."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Literal

from pydantic import Field, model_validator

from ers.schema.envelope import ERSModel, HasProvenance

QUANTILE_KEYS: tuple[str, ...] = ("p05", "p10", "p25", "p50", "p75", "p80", "p90", "p95")
QUANTILE_LEVELS: dict[str, float] = {k: int(k[1:]) / 100 for k in QUANTILE_KEYS}

DistFamily = Literal["point", "lognormal", "shifted_lognormal", "student_t", "quantile_table"]

_REQUIRED_PARAMS: dict[str, set[str]] = {
    "point": {"value"},
    "lognormal": {"mu", "sigma"},
    "shifted_lognormal": {"mu", "sigma", "shift"},
    "student_t": {"df", "loc", "scale"},
    "quantile_table": set(),
}


class CalibrationInfo(ERSModel):
    method: Literal["none", "split_conformal", "mondrian_conformal", "variance_recalibration"]
    nominal_levels: list[float]
    calib_set_size: int
    empirical_coverage: dict[str, float] = Field(default_factory=dict)


class DurationDistribution(HasProvenance):
    unit: Literal["days"] = "days"
    family: DistFamily
    params: dict[str, float] = Field(default_factory=dict)
    quantiles: dict[str, float]
    mean: float
    std: float = Field(ge=0.0)
    lower_bound: float = 0.0
    calibration: CalibrationInfo | None = None

    @model_validator(mode="after")
    def _check(self) -> DurationDistribution:
        missing = set(QUANTILE_KEYS) - set(self.quantiles)
        if missing:
            raise ValueError(f"DurationDistribution.quantiles missing keys: {sorted(missing)}")
        vals = [self.quantiles[k] for k in QUANTILE_KEYS]
        if any(b < a - 1e-9 for a, b in zip(vals, vals[1:], strict=False)):
            raise ValueError(f"DurationDistribution.quantiles must be non-decreasing: {vals}")
        need = _REQUIRED_PARAMS[self.family]
        if not need <= set(self.params):
            raise ValueError(f"family {self.family} needs params {sorted(need)}, got {sorted(self.params)}")
        if self.family in ("lognormal", "shifted_lognormal") and self.params["sigma"] < 0:
            raise ValueError("sigma must be >= 0")
        if self.family == "student_t" and (self.params["df"] <= 0 or self.params["scale"] < 0):
            raise ValueError("student_t needs df > 0 and scale >= 0")
        return self


class DateDistribution(ERSModel):
    anchor: date
    offset: DurationDistribution

    def quantile_dates(self) -> dict[str, date]:
        return {k: self.anchor + timedelta(days=round(v)) for k, v in self.offset.quantiles.items()}
