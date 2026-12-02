"""Runtime distributions: one `Dist` class behind every `DurationDistribution` (T1.4, MD §6.4).

Every uncertain duration in the suite is consumed through `ppf(u)`, so the copula in the simulator can drive
any family with correlated uniforms. Families:

- point:              {value}
- lognormal:          {mu, sigma}               y = exp(mu + sigma·z)
- shifted_lognormal:  {mu, sigma, shift}        y = shift + exp(mu + sigma·z)
- student_t:          {df, loc, scale}          y = loc + scale·t_df^{-1}(u), floored at lower_bound
- quantile_table:     quantiles p05…p95, linear in u between knots; beyond p05/p95, log(y) is extrapolated
                      linearly in z = Φ^{-1}(u) with the slope of the last two knots (lognormal-like tails).

All families are floored at `lower_bound`. `truncate_below(e)` returns the distribution of the remaining
duration y − e given y > e (inverse-CDF on [F(e), 1]), used for stages already in progress.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence

import numpy as np
from scipy import special

from ers.schema.dist import QUANTILE_KEYS, QUANTILE_LEVELS, CalibrationInfo, DurationDistribution
from ers.schema.envelope import Provenance

U_EPS = 1e-12
_LEVELS = np.array([QUANTILE_LEVELS[k] for k in QUANTILE_KEYS])
_Z_GRID = np.linspace(-8.5, 8.5, 6001)
_U_GRID = special.ndtr(_Z_GRID)
_W_GRID = np.exp(-0.5 * _Z_GRID**2) / np.sqrt(2 * np.pi) * (_Z_GRID[1] - _Z_GRID[0])
_W_GRID = _W_GRID / _W_GRID.sum()  # quadrature weights for E[g(Z)], Z ~ N(0,1)


def _as_array(x) -> np.ndarray:
    return np.asarray(x, dtype=float)


class Dist:
    """Vectorised quantile / CDF / sampling for one duration distribution."""

    def __init__(
        self,
        family: str,
        params: Mapping[str, float] | None = None,
        quantiles: Mapping[str, float] | None = None,
        lower_bound: float = 0.0,
        *,
        _u_range: tuple[float, float] = (0.0, 1.0),
        _offset: float = 0.0,
    ) -> None:
        self.family = family
        self.params = dict(params or {})
        self.lower_bound = float(lower_bound)
        self._u_lo, self._u_hi = _u_range
        self._offset = float(_offset)  # subtracted after the base ppf (truncation)
        if family == "quantile_table":
            if quantiles is None:
                raise ValueError("quantile_table needs quantiles")
            self._q = np.maximum.accumulate(np.array([float(quantiles[k]) for k in QUANTILE_KEYS]))
        elif quantiles is not None:
            self._q = np.array([float(quantiles[k]) for k in QUANTILE_KEYS])
        else:
            self._q = None
        self._base_ppf: Callable[[np.ndarray], np.ndarray] = self._make_base_ppf()

    # ------------------------------------------------------------------ construction
    @classmethod
    def of(cls, dd: DurationDistribution) -> Dist:
        return cls(dd.family, dd.params, dd.quantiles, dd.lower_bound)

    @property
    def is_truncated(self) -> bool:
        return self._u_lo > 0.0 or self._u_hi < 1.0 or self._offset != 0.0

    def _make_base_ppf(self) -> Callable[[np.ndarray], np.ndarray]:
        p, lb = self.params, self.lower_bound
        f = self.family
        if f == "point":
            v = float(p["value"])
            return lambda u: np.full(np.shape(u), max(v, lb))
        if f == "lognormal":
            mu, s = float(p["mu"]), float(p["sigma"])
            return lambda u: np.maximum(np.exp(mu + s * special.ndtri(u)), lb)
        if f == "shifted_lognormal":
            mu, s, sh = float(p["mu"]), float(p["sigma"]), float(p["shift"])
            return lambda u: np.maximum(sh + np.exp(mu + s * special.ndtri(u)), lb)
        if f == "student_t":
            df, loc, sc = float(p["df"]), float(p["loc"]), float(p["scale"])
            return lambda u: np.maximum(loc + sc * special.stdtrit(df, u), lb)
        if f == "quantile_table":
            return self._table_ppf
        raise ValueError(f"unknown family {f!r}")

    def _table_ppf(self, u: np.ndarray) -> np.ndarray:
        q, lv = self._q, _LEVELS
        x = np.interp(u, lv, q)
        z = special.ndtri(np.clip(u, U_EPS, 1 - U_EPS))
        lo_mask, hi_mask = u < lv[0], u > lv[-1]
        if lo_mask.any():
            x[lo_mask] = self._tail(z[lo_mask], q[0], q[1], lv[0], lv[1], anchor_first=True)
        if hi_mask.any():
            x[hi_mask] = self._tail(z[hi_mask], q[-2], q[-1], lv[-2], lv[-1], anchor_first=False)
        return np.maximum(x, self.lower_bound)

    @staticmethod
    def _tail(z, qa, qb, ua, ub, anchor_first: bool) -> np.ndarray:
        za, zb = special.ndtri(ua), special.ndtri(ub)
        anchor_z, anchor_q = (za, qa) if anchor_first else (zb, qb)
        if qa > 0 and qb > 0:
            slope = (np.log(qb) - np.log(qa)) / (zb - za)
            return np.exp(np.log(anchor_q) + slope * (z - anchor_z))
        slope = (qb - qa) / (zb - za)
        return anchor_q + slope * (z - anchor_z)

    # ------------------------------------------------------------------ core API
    def ppf(self, u) -> np.ndarray:
        u = np.clip(_as_array(u), U_EPS, 1 - U_EPS)
        uu = self._u_lo + u * (self._u_hi - self._u_lo)
        x = self._base_ppf(np.clip(uu, U_EPS, 1 - U_EPS)) - self._offset
        return np.maximum(x, 0.0) if self.is_truncated else x

    def _base_cdf(self, x: np.ndarray) -> np.ndarray:
        p, lb, f = self.params, self.lower_bound, self.family
        if f == "point":
            return (x >= max(float(p["value"]), lb)).astype(float)
        if f in ("lognormal", "shifted_lognormal"):
            mu, s = float(p["mu"]), float(p["sigma"])
            sh = float(p.get("shift", 0.0)) if f == "shifted_lognormal" else 0.0
            y = x - sh
            with np.errstate(divide="ignore", invalid="ignore"):
                if s == 0:
                    out = (y >= np.exp(mu)).astype(float)
                else:
                    out = np.where(y > 0, special.ndtr((np.log(np.where(y > 0, y, 1.0)) - mu) / s), 0.0)
        elif f == "student_t":
            df, loc, sc = float(p["df"]), float(p["loc"]), float(p["scale"])
            out = (x >= loc).astype(float) if sc == 0 else special.stdtr(df, (x - loc) / sc)
        else:  # quantile_table: invert the ppf on a dense grid
            xs = self._table_ppf(_U_GRID.copy())
            xs = xs + np.arange(xs.size) * 1e-12  # strictly increasing for interp
            out = np.interp(x, xs, _U_GRID, left=0.0, right=1.0)
        return np.where(x < lb, 0.0, out)

    def cdf(self, x) -> np.ndarray:
        x = _as_array(x)
        base = self._base_cdf(x + self._offset)
        if not self.is_truncated:
            return base
        width = self._u_hi - self._u_lo
        out = np.clip((base - self._u_lo) / width, 0.0, 1.0) if width > 0 else (x >= 0).astype(float)
        return np.where(x < 0, 0.0, out)

    def sample(self, n: int, rng: np.random.Generator) -> np.ndarray:
        return self.ppf(rng.random(n))

    def quantiles(self) -> dict[str, float]:
        vals = np.maximum.accumulate(self.ppf(_LEVELS))
        return {k: float(v) for k, v in zip(QUANTILE_KEYS, vals, strict=True)}

    def _moments(self) -> tuple[float, float]:
        f, p = self.family, self.params
        if not self.is_truncated:
            if f == "point":
                return max(float(p["value"]), self.lower_bound), 0.0
            if f in ("lognormal", "shifted_lognormal") and self.lower_bound <= float(p.get("shift", 0.0)):
                mu, s = float(p["mu"]), float(p["sigma"])
                m = np.exp(mu + s * s / 2) + (float(p.get("shift", 0.0)) if f == "shifted_lognormal" else 0.0)
                var = (np.exp(s * s) - 1) * np.exp(2 * mu + s * s)
                return float(m), float(np.sqrt(var))
        x = self.ppf(_U_GRID)
        m = float(np.sum(_W_GRID * x))
        var = float(np.sum(_W_GRID * (x - m) ** 2))
        return m, float(np.sqrt(max(var, 0.0)))

    def mean(self) -> float:
        return self._moments()[0]

    def std(self) -> float:
        return self._moments()[1]

    def truncate_below(self, elapsed: float) -> Dist:
        """Distribution of the remaining duration y − e, given y > e."""
        e = float(elapsed)
        if e <= 0:
            return self
        if self.is_truncated:
            raise ValueError("truncate_below on an already truncated Dist is not supported")
        if self.family == "point":
            return Dist("point", {"value": max(float(self.params["value"]) - e, 0.0)})
        f_e = float(self._base_cdf(np.array([e]))[0])
        f_e = min(f_e, 1 - 1e-9)  # beyond the support: keep a sliver of tail so the result stays finite
        return Dist(self.family, self.params, self._quantile_dict(), self.lower_bound,
                    _u_range=(f_e, 1.0), _offset=e)

    def _quantile_dict(self) -> dict[str, float] | None:
        if self._q is None:
            return None
        return {k: float(v) for k, v in zip(QUANTILE_KEYS, self._q, strict=True)}

    def to_schema(self, provenance: Sequence[Provenance], calibration: CalibrationInfo | None = None
                  ) -> DurationDistribution:
        m, s = self._moments()
        if self.is_truncated:
            return DurationDistribution(family="quantile_table", params={}, quantiles=self.quantiles(), mean=m,
                                        std=s, lower_bound=0.0, calibration=calibration,
                                        provenance=list(provenance))
        return DurationDistribution(family=self.family, params=self.params, quantiles=self.quantiles(), mean=m,
                                    std=s, lower_bound=self.lower_bound, calibration=calibration,
                                    provenance=list(provenance))


# ---------------------------------------------------------------------- constructors
def make(family: str, params: Mapping[str, float] | None, provenance: Sequence[Provenance], *,
         quantiles: Mapping[str, float] | None = None, lower_bound: float = 0.0,
         calibration: CalibrationInfo | None = None) -> DurationDistribution:
    return Dist(family, params, quantiles, lower_bound).to_schema(provenance, calibration)


def point(value: float, provenance: Sequence[Provenance]) -> DurationDistribution:
    return make("point", {"value": float(value)}, provenance)


def from_lognormal(mu: float, sigma: float, provenance: Sequence[Provenance], lower_bound: float = 0.0,
                   calibration: CalibrationInfo | None = None) -> DurationDistribution:
    return make("lognormal", {"mu": float(mu), "sigma": float(sigma)}, provenance, lower_bound=lower_bound,
                calibration=calibration)


def from_shifted_lognormal(mu: float, sigma: float, shift: float, provenance: Sequence[Provenance],
                           lower_bound: float = 0.0) -> DurationDistribution:
    return make("shifted_lognormal", {"mu": float(mu), "sigma": float(sigma), "shift": float(shift)}, provenance,
                lower_bound=lower_bound)


def from_student_t(df: float, loc: float, scale: float, provenance: Sequence[Provenance],
                   lower_bound: float = 0.0) -> DurationDistribution:
    return make("student_t", {"df": float(df), "loc": float(loc), "scale": float(scale)}, provenance,
                lower_bound=lower_bound)


def from_quantiles(quantiles: Mapping[str, float], provenance: Sequence[Provenance], lower_bound: float = 0.0,
                   calibration: CalibrationInfo | None = None) -> DurationDistribution:
    return make("quantile_table", {}, provenance, quantiles=quantiles, lower_bound=lower_bound,
                calibration=calibration)


def from_samples(samples, provenance: Sequence[Provenance], lower_bound: float = 0.0) -> DurationDistribution:
    x = _as_array(samples).ravel()
    if x.size == 0:
        raise ValueError("from_samples needs at least one sample")
    q = np.maximum.accumulate(np.quantile(x, _LEVELS))
    return DurationDistribution(
        family="quantile_table", params={}, quantiles=dict(zip(QUANTILE_KEYS, map(float, q), strict=True)),
        mean=float(x.mean()), std=float(x.std()), lower_bound=lower_bound, provenance=list(provenance))


def lognormal_from_median_p90(median: float, p90_over_p50: float) -> tuple[float, float]:
    """(mu, sigma) of a lognormal with the given median and P90/P50 ratio (σ = ln(ratio)/z_0.9)."""
    return float(np.log(median)), float(np.log(p90_over_p50) / special.ndtri(0.9))


QUANTILE_LEVELS = QUANTILE_LEVELS  # re-export for callers
