"""Split conformal calibration on normalized log residuals, per category (Mondrian) (T3.2.3, MD §7.2).

    r_j = (log y_j − μ̂_j) / σ̂_j     on the calibration fold (split by project, not by row)
    upper knots (q > 0.5): the ⌈(n+1)·q⌉-th order statistic; lower knots (q < 0.5): the ⌊(n+1)·q⌋-th
    p50: the median residual. Knots p05/p95 bound the 90% interval, p10/p90 the 80%, p25/p75 the 50%.

Mondrian (per category) when the category has ≥ `min_rows` calibration rows, otherwise pooled (with a warning).
"""

from __future__ import annotations

import math

import numpy as np

from ers.schema.dist import QUANTILE_KEYS, QUANTILE_LEVELS

LEVEL_KNOTS = {0.5: ("p25", "p75"), 0.8: ("p10", "p90"), 0.9: ("p05", "p95")}


def residual_knots(r: np.ndarray) -> dict[str, float]:
    r = np.sort(np.asarray(r, dtype=float))
    n = r.size
    out: dict[str, float] = {}
    for k in QUANTILE_KEYS:
        q = QUANTILE_LEVELS[k]
        if q == 0.5:
            out[k] = float(np.median(r))
            continue
        if q > 0.5:
            idx = math.ceil((n + 1) * q)
            out[k] = float(r[min(idx, n) - 1])
        else:
            idx = math.floor((n + 1) * q)
            out[k] = float(r[max(idx, 1) - 1])
    # no crossing
    vals = np.maximum.accumulate(np.array([out[k] for k in QUANTILE_KEYS]))
    return dict(zip(QUANTILE_KEYS, map(float, vals), strict=True))


def coverage(r: np.ndarray, knots: dict[str, float]) -> dict[str, float]:
    r = np.asarray(r, dtype=float)
    if r.size == 0:
        return {}
    return {str(lv): float(np.mean((r >= knots[lo]) & (r <= knots[hi]))) for lv, (lo, hi) in LEVEL_KNOTS.items()}


def calibrate(r: np.ndarray, cats: np.ndarray, min_rows: int) -> tuple[dict[str, dict[str, float]], dict[str, int],
                                                                      list[str]]:
    """Returns ({category or '_pooled' → knots}, {category → calib size}, warnings)."""
    r, cats = np.asarray(r, dtype=float), np.asarray(cats).astype(str)
    out = {"_pooled": residual_knots(r)}
    sizes = {"_pooled": int(r.size)}
    warns = []
    for c in sorted(set(cats.tolist())):
        m = cats == c
        sizes[c] = int(m.sum())
        if m.sum() >= min_rows:
            out[c] = residual_knots(r[m])
        else:
            warns.append(f"{c}: only {int(m.sum())} calibration rows; pooled conformal used")
    return out, sizes, warns
