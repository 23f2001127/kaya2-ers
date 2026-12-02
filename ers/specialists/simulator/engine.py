"""Vectorized Monte Carlo forward pass (T3.4.3, MD §7.4).

    durations: D[:, j] = ppf_j(U[:, j]), U from the copula (each node keeps its own marginal)
    start_j  = max(earliest_j, max_{i ∈ pred(j)} finish_i + lag_ij)
    finish_j = start_j + d_j               (anchor nodes: finish_j = max(a_j, max_pred finish))
"""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np

from ers.common.rng import make_rng
from ers.specialists.simulator.copula import correlated_uniforms
from ers.specialists.simulator.graph import Graph

DTYPE = np.float32


def sample_durations(g: Graph, n: int, rng: np.random.Generator | int, independent: bool = False) -> np.ndarray:
    """D[n, g.n]: per-node durations (dur), finish-date offsets (anchor) or values (fixed); inputs stay 0."""
    rng = make_rng(rng)
    D = np.zeros((n, g.n), dtype=DTYPE)
    unc = g.uncertain_idx()
    U = correlated_uniforms(n, [g.nodes[j].factors for j in unc], rng, independent) if unc else None
    for k, j in enumerate(unc):
        D[:, j] = g.nodes[j].dist.ppf(U[:, k])
    for j, nd in enumerate(g.nodes):
        if nd.kind == "fixed":
            D[:, j] = nd.value
        elif nd.kind in ("dur", "anchor") and not nd.uncertain and nd.dist is not None:
            D[:, j] = float(nd.dist.ppf(np.array([0.5]))[0])
    return D


def forward(g: Graph, D: np.ndarray, *, inputs: Mapping[int, np.ndarray] | None = None,
            shift: Mapping[int, float | np.ndarray] | None = None, track: bool = True
            ) -> tuple[np.ndarray, np.ndarray | None]:
    """Finish times F[n, g.n] and the binding predecessor of each node (−1 = none) for critical-path tracing."""
    n = D.shape[0]
    F = np.empty((n, g.n), dtype=DTYPE)
    arg = np.full((n, g.n), -1, dtype=np.int32) if track else None
    inputs = inputs or {}
    shift = shift or {}
    for j, nd in enumerate(g.nodes):
        kind = nd.kind
        if kind == "input":
            F[:, j] = inputs[j]
        elif kind == "fixed":
            F[:, j] = D[:, j]
        else:
            pidx = g.pred_idx[j]
            if pidx.size:
                if pidx.size == 1:
                    m = F[:, pidx[0]] + g.pred_lag[j][0]
                    a = np.full(n, pidx[0], dtype=np.int32) if track else None
                else:
                    P = F[:, pidx] + g.pred_lag[j][None, :]
                    k = P.argmax(axis=1)
                    m = P[np.arange(n), k]
                    a = pidx[k].astype(np.int32) if track else None
            else:
                m, a = None, None
            if kind == "dur":
                if m is None:
                    start = np.full(n, nd.earliest or 0.0, dtype=DTYPE)
                    a = np.full(n, -1, dtype=np.int32) if track else None
                elif nd.earliest is not None:
                    later = nd.earliest > m
                    start = np.where(later, DTYPE(nd.earliest), m)
                    if track:
                        a = np.where(later, -1, a)
                else:
                    start = m
                F[:, j] = start + D[:, j]
            else:  # anchor
                x = D[:, j]
                if m is None:
                    F[:, j] = x
                    a = np.full(n, -1, dtype=np.int32) if track else None
                else:
                    own = x >= m
                    F[:, j] = np.where(own, x, m)
                    if track:
                        a = np.where(own, -1, a)
            if track:
                arg[:, j] = a
        if j in shift:
            F[:, j] = F[:, j] + shift[j]
    return F, arg


def critical_mask(g: Graph, arg: np.ndarray, end: int | None = None) -> np.ndarray:
    """on[s, j] = node j lies on scenario s's critical path (traced back along binding predecessors)."""
    n = arg.shape[0]
    end = g.energization if end is None else end
    on = np.zeros((n, g.n), dtype=bool)
    rows = np.arange(n)
    cur = np.full(n, end, dtype=np.int64)
    active = np.ones(n, dtype=bool)
    for _ in range(g.n + 1):
        if not active.any():
            break
        on[rows[active], cur[active]] = True
        nxt = arg[rows, cur]
        active &= nxt >= 0
        cur = np.where(active, nxt, cur)
    return on


def run(g: Graph, n: int, seed: int, independent: bool = False, track: bool = True):
    D = sample_durations(g, n, seed, independent)
    F, arg = forward(g, D, track=track)
    return D, F, arg


def sample_uniforms_by_id(g: Graph, n: int, rng: np.random.Generator | int, independent: bool = False
                          ) -> dict[str, np.ndarray]:
    """Copula uniforms keyed by node id, so several graph variants can share them (common random numbers)."""
    rng = make_rng(rng)
    unc = g.uncertain_idx()
    if not unc:
        return {}
    U = correlated_uniforms(n, [g.nodes[j].factors for j in unc], rng, independent)
    return {g.nodes[j].id: U[:, k] for k, j in enumerate(unc)}


def durations_from_uniforms(g: Graph, U: dict[str, np.ndarray], n: int, rng: np.random.Generator | int = 0
                            ) -> np.ndarray:
    """D for graph g from shared uniforms; nodes without a shared column draw independently from `rng`."""
    rng = make_rng(rng)
    D = np.zeros((n, g.n), dtype=DTYPE)
    for j, nd in enumerate(g.nodes):
        if nd.kind == "fixed":
            D[:, j] = nd.value
        elif nd.kind in ("dur", "anchor") and nd.dist is not None:
            if nd.uncertain:
                u = U.get(nd.id)
                D[:, j] = nd.dist.ppf(u if u is not None else rng.random(n))
            else:
                D[:, j] = float(nd.dist.ppf(np.array([0.5]))[0])
    return D
