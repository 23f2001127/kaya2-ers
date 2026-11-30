"""Vendor promise sequences (T2.5, MD §9.3 step 4).

A vendor at time t with true remaining time R = A − t states a horizon h (promised date p = t + h) such that

    A − p = b_eff · h + σ_v · sqrt(h) · ε,      ε ~ N(0, 1)

i.e. the inverse of S3's slip model. Solving R = (1 + b)·h + σ·sqrt(h)·ε for s = sqrt(h):

    s = (−σε + sqrt(σ²ε² + 4(1+b)R)) / (2(1+b))

"Late-revealing" vendors (deliberate misspecification): b_eff = b · (1 + 0.5 · (1 − R/R0)).
News shocks: before `shock_at` the vendor believes A_pre; afterwards the true A.
"""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np

from ers.generator.model import PromiseT, VendorT
from ers.schema import Stage


def solve_horizon(R: float, b: float, sigma: float, eps: float) -> float:
    R = max(R, 0.5)
    k = 1.0 + b
    s = (-sigma * eps + np.sqrt(sigma**2 * eps**2 + 4 * k * R)) / (2 * k)
    return float(max(s, 0.0) ** 2)


def promise_sequence(
    item_id: str, vendor: VendorT, stage: Stage, start: date, actual: date, rng: np.random.Generator, *,
    until: date | None = None, project_id: str = "", cadence: tuple[int, int] = (14, 42),
    belief_before: tuple[date, date] | None = None, forced_times: list[date] | None = None,
) -> list[PromiseT]:
    """Promises from `start` until the milestone happens (or `until`).

    belief_before = (shock_at, A_pre): before shock_at the vendor's information points to A_pre.
    forced_times: extra statement dates (e.g. right after a shock, for the demo story).
    """
    out: list[PromiseT] = []
    end = min(actual, until) if until else actual
    t = start
    times: list[date] = []
    while t < end:
        times.append(t)
        t = t + timedelta(days=int(rng.integers(cadence[0], cadence[1] + 1)))
    for ft in forced_times or []:
        if start <= ft < end and ft not in times:
            times.append(ft)
    times.sort()
    R0 = max((actual - start).days, 1)
    for t in times:
        a_believed = actual
        if belief_before and t < belief_before[0]:
            a_believed = belief_before[1]
        R = (a_believed - t).days
        if R <= 0:
            continue
        b = vendor.bias
        if vendor.late_revealing:
            b = b * (1 + 0.5 * (1 - R / R0))
        h = solve_horizon(R, b, vendor.sigma, float(rng.standard_normal()))
        p = t + timedelta(days=max(1, int(round(h))))
        out.append(PromiseT(item_id=item_id, vendor_id=vendor.vendor_id, stage=stage, stated_at=t,
                            promised_date=p, actual_date=actual, horizon_days=float((p - t).days),
                            project_id=project_id))
    return out
