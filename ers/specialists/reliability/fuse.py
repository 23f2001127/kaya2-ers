"""Inside view ⊕ outside view by quantile averaging (T3.3.4, MD §7.3).

    w = Var_out / (Var_in + Var_out)            more weight to the tighter view
    Q_fused(u) = w · Q_in(u) + (1 − w) · Q_out(u)
    z = |median_in − median_out| / sqrt(Var_in + Var_out)

Quantile averaging (Vincentization) keeps skew. The fused distribution is a quantile table on a fine u-grid,
reduced to the schema's knots p05…p95 (tails extrapolated by `Dist`).
"""

from __future__ import annotations

import numpy as np

from ers.common.dist import Dist
from ers.schema.dist import QUANTILE_KEYS, QUANTILE_LEVELS

_LEVELS = np.array([QUANTILE_LEVELS[k] for k in QUANTILE_KEYS])


def fuse(inside: Dist, outside: Dist) -> tuple[Dist, float, float]:
    """Returns (fused Dist, disagreement z, weight on the inside view)."""
    v_in, v_out = inside.std() ** 2, outside.std() ** 2
    tot = v_in + v_out
    w = 0.5 if tot <= 0 else v_out / tot
    q = w * inside.ppf(_LEVELS) + (1 - w) * outside.ppf(_LEVELS)
    q = np.maximum.accumulate(q)
    med_in, med_out = float(inside.ppf(0.5)[()]), float(outside.ppf(0.5)[()])
    z = abs(med_in - med_out) / np.sqrt(tot) if tot > 0 else (0.0 if med_in == med_out else np.inf)
    lb = min(inside.lower_bound, outside.lower_bound)
    fused = Dist("quantile_table", quantiles=dict(zip(QUANTILE_KEYS, map(float, q), strict=True)), lower_bound=lb)
    return fused, float(z), float(w)


def agreement_factor(z: float, flag: float = 2.0, human: float = 3.0) -> float:
    """c_agree from MD §7.3."""
    if z <= flag:
        return 1.0
    if z <= human:
        return 0.5
    return 0.2
