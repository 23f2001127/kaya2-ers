"""Risk metrics from simulated finish times (T3.4.4, MD §7.4)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import numpy as np

from ers.common.dates import from_offset
from ers.specialists.simulator.graph import Graph

DATE_KEYS = {"p10": 0.10, "p50": 0.50, "p80": 0.80, "p90": 0.90}


@dataclass
class Summary:
    p_on_time: float
    quantile_offsets: dict[str, float]
    expected_delay_days: float
    expected_loss: float
    mcse_loss: float
    mcse_p: float
    var90: float
    cvar90: float


def loss(T_E: np.ndarray, target_off: float, cost_per_day: float) -> tuple[np.ndarray, np.ndarray]:
    delay = np.maximum(0.0, T_E.astype(np.float64) - target_off)
    return delay, cost_per_day * delay


def summarize(T_E: np.ndarray, target_off: float, cost_per_day: float, extra_cost: np.ndarray | None = None
              ) -> Summary:
    delay, L = loss(T_E, target_off, cost_per_day)
    if extra_cost is not None:
        L = L + extra_cost
    n = L.size
    p = float(np.mean(T_E <= target_off))
    var90 = float(np.quantile(L, 0.9))
    tail = L[L >= var90]
    return Summary(
        p_on_time=p, quantile_offsets={k: float(np.quantile(T_E, q)) for k, q in DATE_KEYS.items()},
        expected_delay_days=float(delay.mean()), expected_loss=float(L.mean()),
        mcse_loss=float(L.std(ddof=1) / np.sqrt(n)) if n > 1 else 0.0,
        mcse_p=float(np.sqrt(max(p * (1 - p), 1e-12) / n)), var90=var90,
        cvar90=float(tail.mean()) if tail.size else var90,
    )


def quantile_dates(s: Summary, as_of: date) -> dict[str, date]:
    return {k: from_offset(np.ceil(v), as_of) for k, v in s.quantile_offsets.items()}


def criticality(g: Graph, on: np.ndarray) -> dict[str, float]:
    return {i: float(on[:, idx].any(axis=1).mean()) for i, idx in g.item_nodes.items()}


def _ranks(x: np.ndarray) -> np.ndarray:
    """Column-wise ranks (average-free; ties broken by order, fine for continuous sims)."""
    r = np.empty_like(x, dtype=np.float64)
    order = np.argsort(x, axis=0, kind="stable")
    cols = np.arange(x.shape[1])[None, :]
    r[order, cols] = np.arange(x.shape[0])[:, None]
    return r


def cruciality(g: Graph, F: np.ndarray) -> dict[str, float]:
    """Spearman correlation between each item's arrival and T_E (vectorized via rank transform)."""
    items = list(g.item_onsite)
    if not items:
        return {}
    A = F[:, [g.item_onsite[i] for i in items]]
    t = F[:, g.energization][:, None]
    ra, rt = _ranks(A), _ranks(t)
    ra -= ra.mean(axis=0)
    rt -= rt.mean(axis=0)
    den = np.sqrt((ra**2).sum(axis=0) * (rt**2).sum(axis=0))
    with np.errstate(invalid="ignore", divide="ignore"):
        rho = (ra * rt).sum(axis=0) / den
    # constant arrival (already on site): no co-movement
    sd = A.std(axis=0)
    rho = np.where((den > 0) & (sd > 1e-9), rho, 0.0)
    return {i: float(v) for i, v in zip(items, rho, strict=True)}


def p_late_vs_roj(g: Graph, F: np.ndarray, roj_off: dict[str, float]) -> dict[str, float]:
    return {i: float(np.mean(F[:, j] > roj_off[i])) for i, j in g.item_onsite.items() if i in roj_off}


def histogram(T_E: np.ndarray, as_of: date, target_off: float, max_bins: int = 40) -> list[dict]:
    """Probability mass of T_E per bin of whole days (bin width ≥ 1 day; tails folded into the end bins).

    Each bin: {start, end (exclusive), p, on_time (bin ends on or before the target)}."""
    t = np.ceil(T_E.astype(np.float64))
    lo, hi = np.floor(np.quantile(t, 0.005)), np.ceil(np.quantile(t, 0.995)) + 1
    width = max(1.0, float(np.ceil((hi - lo) / max_bins)))
    edges = np.arange(lo, hi + width, width)
    counts, _ = np.histogram(np.clip(t, edges[0], edges[-1] - 1e-9), bins=edges)
    p = counts / max(t.size, 1)
    return [{"start": from_offset(float(a), as_of).isoformat(), "end": from_offset(float(b), as_of).isoformat(),
             "p": float(q), "on_time": bool(b - 1 <= target_off)} for a, b, q in zip(edges[:-1], edges[1:], p,
                                                                                    strict=True)]
