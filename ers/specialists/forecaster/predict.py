"""Calibrated stage-duration distributions for feature rows (MD §7.2).

    quantile_k = exp(μ̂ + r_k · σ̂)     r_k = conformal residual knot (Mondrian by category)

The result is a `quantile_table` DurationDistribution, so the asymmetry of the residuals is kept. `table_ppf` is
a row-vectorized twin of `Dist._table_ppf` (linear between knots, log-linear tails in z) for Monte Carlo use.
"""

from __future__ import annotations

import numpy as np
from scipy import special

from ers.schema.dist import QUANTILE_KEYS, QUANTILE_LEVELS

LEVELS = np.array([QUANTILE_LEVELS[k] for k in QUANTILE_KEYS])
_Z = special.ndtri(LEVELS)


def knot_arrays(model, rows, stage: str) -> np.ndarray:
    m = model.stages[stage]
    mu, sig = m.mu(rows), m.sig(rows)
    r = np.array([[model.knots_for(stage, row.category)[0][k] for k in QUANTILE_KEYS] for row in rows])
    return np.exp(mu[:, None] + r * sig[:, None])


def table_ppf(q: np.ndarray, u: np.ndarray) -> np.ndarray:
    """q[n, 8] knots, u[n, m] uniforms → x[n, m]."""
    u = np.clip(u, 1e-12, 1 - 1e-12)
    n = q.shape[0]
    idx = np.clip(np.searchsorted(LEVELS, u, side="right") - 1, 0, len(LEVELS) - 2)
    rows = np.arange(n)[:, None]
    ua, ub = LEVELS[idx], LEVELS[idx + 1]
    qa, qb = q[rows, idx], q[rows, idx + 1]
    x = qa + (qb - qa) * (u - ua) / (ub - ua)
    z = special.ndtri(u)
    lo, hi = u < LEVELS[0], u > LEVELS[-1]
    if lo.any() or hi.any():
        lq = np.log(np.maximum(q, 1e-9))
        slope_lo = (lq[:, 1] - lq[:, 0]) / (_Z[1] - _Z[0])
        slope_hi = (lq[:, -1] - lq[:, -2]) / (_Z[-1] - _Z[-2])
        xl = np.exp(lq[:, [0]] + slope_lo[:, None] * (z - _Z[0]))
        xh = np.exp(lq[:, [-1]] + slope_hi[:, None] * (z - _Z[-1]))
        x = np.where(lo, xl, x)
        x = np.where(hi, xh, x)
    return np.maximum(x, 0.0)
