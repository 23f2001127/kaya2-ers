"""Stage B: sample-average-approximation MILP (T3.5.3, MD §7.5.3).

Scenarios s = 1..K (durations pre-sampled, including every action's Bernoulli outcome).
    min  (c/K) Σ_s u_s + Σ_a cost_a y_a
    s.t. t_{j,s} ≥ t_{i,s} + lag_ij + d_{j,s} + Σ_{a→j} Δ_{a,j,s} y_a     for each arc i→j (dur nodes)
         t_{j,s} ≥ earliest_j + d_{j,s} + Σ_a Δ_{a,j,s} y_a                (source / earliest-start)
         t_{j,s} ≥ x_{j,s} + Σ_a Δ_{a,j,s} y_a,   t_{j,s} ≥ t_{i,s} + lag   (anchored milestones)
         u_s ≥ t_{E,s} − D,  u ≥ 0,   Σ_a cost_a y_a ≤ B,   Σ_{a∈g} y_a ≤ 1 per exclusive group
Minimization pushes each t to its longest-path value, so the linearization is exact. Only nodes downstream of an
action-affected node carry variables; every other node's finish is a per-scenario constant. Structural actions
(RESEQUENCE / TEMP_POWER / ALT_SOURCE) are fixed per variant; the temp-power rental is evaluated at the no-action
schedule inside the MILP (exactly, out of sample).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np
from scipy import sparse
from scipy.optimize import Bounds, LinearConstraint, milp

from ers.schema import Action
from ers.specialists.planner.effects import apply_actions
from ers.specialists.planner.evaluate import PlanEvaluator
from ers.specialists.simulator.engine import forward
from ers.specialists.simulator.graph import Graph


@dataclass
class MilpResult:
    action_ids: list[str]
    status: str
    optimal: bool
    objective: float | None
    n_vars: int = 0
    n_rows: int = 0
    notes: list[str] = field(default_factory=list)


def _ancestors(g: Graph, end: int) -> set[int]:
    seen, stack = set(), [end]
    while stack:
        x = stack.pop()
        if x not in seen:
            seen.add(x)
            stack.extend(int(p) for p in g.pred_idx[x])
    return seen


def _descendants(g: Graph, start: set[int]) -> set[int]:
    succ: dict[int, list[int]] = {j: [] for j in range(g.n)}
    for j in range(g.n):
        for p in g.pred_idx[j]:
            succ[int(p)].append(j)
    seen, stack = set(), list(start)
    while stack:
        x = stack.pop()
        if x not in seen:
            seen.add(x)
            stack.extend(succ[x])
    return seen


def _push(rows: list, cols: list, vals: list, r: np.ndarray, c: np.ndarray, v: np.ndarray) -> None:
    rows.append(r)
    cols.append(c)
    vals.append(v)


def solve_milp(ev: PlanEvaluator, structural: Sequence[Action], dur_actions: Sequence[Action], budget: float | None,
               time_limit: float = 60.0) -> MilpResult:
    structural = list(structural)
    ap0 = apply_actions(ev.g, ev.D, structural, ev.seed, ev._structural)
    g, D0 = ap0.graph, ap0.D
    F0, _ = forward(g, D0, track=False)
    K = D0.shape[0]
    const = float(sum(a.cost for a in structural))
    if ap0.cost_fn is not None:
        const += float(ap0.cost_fn(F0).mean())
    E = g.energization
    anc = _ancestors(g, E)
    # per-action deltas on node durations / anchors
    acts: list[Action] = []
    delta: dict[int, list[tuple[int, np.ndarray]]] = {}   # node → [(action index, Δ[K])]
    for a in dur_actions:
        ap = apply_actions(ev.g, ev.D, structural + [a], ev.seed, ev._structural)
        if ap.graph is not g:
            continue
        diff = ap.D - D0
        cols = [j for j in np.flatnonzero(np.abs(diff).max(axis=0) > 1e-9) if j in anc]
        if not cols:
            continue
        k = len(acts)
        acts.append(a)
        for j in cols:
            delta.setdefault(int(j), []).append((k, diff[:, j].astype(np.float64)))
    spent_struct = sum(a.cost for a in structural)
    remaining = None if budget is None else budget - spent_struct
    if not acts:
        loss = float((ev.c * np.maximum(0.0, F0[:, E] - ev.target)).mean())
        return MilpResult([], "no_duration_actions_affect_energization", True, loss + const)
    V = sorted((_descendants(g, set(delta)) | set(delta)) & anc)
    vpos = {j: k for k, j in enumerate(V)}
    na, nv = len(acts), len(V)
    n_t = nv * K
    n_var = na + n_t + K

    def tcol(j: int) -> np.ndarray:
        return na + vpos[j] * K + np.arange(K)

    rows, cols, vals, lbs = [], [], [], []
    r0 = 0
    srange = np.arange(K)

    def add_block(t_j: int, t_i: int | None, use_delta: bool, lb: np.ndarray) -> None:
        nonlocal r0
        rr = r0 + srange
        _push(rows, cols, vals, rr, tcol(t_j), np.ones(K))
        if t_i is not None:
            _push(rows, cols, vals, rr, tcol(t_i), -np.ones(K))
        if use_delta:
            for k, d in delta.get(t_j, []):
                _push(rows, cols, vals, rr, np.full(K, k), -d)
        lbs.append(lb)
        r0 += K

    for j in V:
        nd = g.nodes[j]
        pidx, plag = g.pred_idx[j], g.pred_lag[j]
        dj = D0[:, j].astype(np.float64)
        if nd.kind == "dur":
            for p, lag in zip(pidx, plag, strict=True):
                p = int(p)
                if p in vpos:
                    add_block(j, p, True, dj + lag)
                else:
                    add_block(j, None, True, dj + lag + F0[:, p])
            if nd.earliest is not None or pidx.size == 0:
                add_block(j, None, True, dj + float(nd.earliest or 0.0))
        elif nd.kind == "anchor":
            add_block(j, None, True, dj)
            for p, lag in zip(pidx, plag, strict=True):
                p = int(p)
                add_block(j, p if p in vpos else None, False,
                          np.full(K, float(lag)) if p in vpos else F0[:, p] + lag)
    # u_s ≥ t_E − D
    rr = r0 + srange
    _push(rows, cols, vals, rr, na + n_t + srange, np.ones(K))
    _push(rows, cols, vals, rr, tcol(E), -np.ones(K))
    lbs.append(np.full(K, -ev.target))
    r0 += K
    A = sparse.csr_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))), shape=(r0, n_var))
    cons = [LinearConstraint(A, np.concatenate(lbs), np.inf)]
    costs = np.array([a.cost for a in acts])
    if remaining is not None:
        row = np.zeros(n_var)
        row[:na] = costs
        cons.append(LinearConstraint(row[None, :], -np.inf, remaining))
    groups: dict[str, list[int]] = {}
    for k, a in enumerate(acts):
        if a.exclusive_group:
            groups.setdefault(a.exclusive_group, []).append(k)
    for ks in groups.values():
        if len(ks) > 1:
            row = np.zeros(n_var)
            row[ks] = 1.0
            cons.append(LinearConstraint(row[None, :], -np.inf, 1.0))
    obj = np.zeros(n_var)
    obj[:na] = costs
    obj[na + n_t:] = ev.c / K
    lb = np.full(n_var, -np.inf)
    ub = np.full(n_var, np.inf)
    lb[:na], ub[:na] = 0.0, 1.0
    lb[na + n_t:] = 0.0
    integ = np.zeros(n_var)
    integ[:na] = 1
    res = milp(obj, constraints=cons, integrality=integ, bounds=Bounds(lb, ub),
               options={"time_limit": float(time_limit), "disp": False})
    if res.x is None:
        return MilpResult([], f"failed: {res.message}", False, None, n_var, r0)
    chosen = [acts[k].action_id for k in range(na) if res.x[k] > 0.5]
    status = "optimal" if res.status == 0 else ("time_limit" if res.status == 1 else f"status_{res.status}")
    return MilpResult(chosen, status, res.status == 0, float(res.fun) + const, n_var, r0)
