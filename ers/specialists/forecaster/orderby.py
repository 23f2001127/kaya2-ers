"""Probabilistic order-by date (T3.2.5, MD §7.2).

    chain = Σ durations SUBMITTAL_PREP … SHIPPING   (Monte Carlo, N = 20 000, seeded)
    order_by(α) = ROJ − Q_chain(α)
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, timedelta

import numpy as np

from ers.common.dist import Dist
from ers.common.rng import make_rng
from ers.schema import DurationDistribution


def chain_samples(dists: Sequence[DurationDistribution], n: int = 20_000, seed: int = 0) -> np.ndarray:
    rng = make_rng(seed)
    total = np.zeros(n)
    for d in dists:
        total += Dist.of(d).ppf(rng.random(n))
    return total


def order_by(roj: date, chain: np.ndarray, alpha: float) -> tuple[date, float]:
    q = float(np.quantile(chain, alpha))
    return roj - timedelta(days=int(np.ceil(q))), q
