"""Revision momentum: a martingale test on a vendor's restated dates (T3.3.3, MD §7.3).

For each (item, milestone) the vendor restates its date over time. Revisions Δ_j = p_{j+1} − p_j are normalized by
sqrt(gap between statements). An honest, well-informed forecaster's revisions have mean 0 and no autocorrelation.
"""

from __future__ import annotations

import numpy as np

from ers.schema import RevisionMomentum


def revisions(keys: np.ndarray, stated: np.ndarray, promised: np.ndarray
              ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Normalized revisions, the group of each, and the raw Δ (days). Inputs: group key, stated day, promised day."""
    keys = np.asarray(keys).astype(str)
    stated = np.asarray(stated, dtype=float)
    promised = np.asarray(promised, dtype=float)
    if keys.size < 2:
        return np.zeros(0), np.zeros(0, dtype=int), np.zeros(0)
    order = np.lexsort((stated, keys))
    k, t, p = keys[order], stated[order], promised[order]
    same = k[1:] == k[:-1]
    gap = t[1:] - t[:-1]
    ok = same & (gap > 0)
    delta = (p[1:] - p[:-1])[ok]
    norm = delta / np.sqrt(gap[ok])
    _, grp = np.unique(k[1:][ok], return_inverse=True)
    return norm, grp, delta


def momentum(keys: np.ndarray, stated: np.ndarray, promised: np.ndarray) -> RevisionMomentum:
    norm, grp, delta = revisions(keys, stated, promised)
    n = int(norm.size)
    if n == 0:
        return RevisionMomentum()
    mean = float(norm.mean())
    sd = float(norm.std(ddof=1)) if n > 1 else 0.0
    t_stat = float(mean / (sd / np.sqrt(n))) if sd > 0 else None
    # consecutive pairs within the same group
    pair = grp[1:] == grp[:-1]
    a, b = norm[:-1][pair], norm[1:][pair]
    lag1 = None
    if a.size >= 3 and a.std() > 0 and b.std() > 0:
        lag1 = float(np.corrcoef(a, b)[0, 1])
    slip_a, slip_b = delta[:-1][pair] > 0, delta[1:][pair] > 0
    k_after = int(np.sum(slip_a))
    k_both = int(np.sum(slip_a & slip_b))
    p_ss = (k_both + 1.0) / (k_after + 2.0)  # Beta(1,1) prior
    # longest run of slips within a group
    best = run = 0
    prev_g = -1
    for g, d in zip(grp, delta, strict=True):
        run = (run + 1 if g == prev_g else 1) if d > 0 else 0
        prev_g = g
        best = max(best, run)
    return RevisionMomentum(n_revisions=n, mean_normalized_revision=mean, t_stat=t_stat, lag1_autocorr=lag1,
                            p_slip_after_slip=float(p_ss), max_consecutive_slips=int(best))


def momentum_sentence(name: str, m: RevisionMomentum, n_items: int) -> str | None:
    if m.n_revisions < 5 or m.p_slip_after_slip is None:
        return None
    if m.max_consecutive_slips >= 3:
        return (f"{name}'s dates have slipped up to {m.max_consecutive_slips} times in a row across {n_items} "
                f"items; after a slip, {m.p_slip_after_slip * 100:.0f}% of next updates slip again.")
    return f"After a slip, {m.p_slip_after_slip * 100:.0f}% of {name}'s next updates slip again."
