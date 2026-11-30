"""Shapley risk ownership (T3.4.5, MD §7.4; Gonçalves-Dosantos, García-Jurado & Costa).

    v(S) = E[L(X)] − E[L(X^S)]     X^S: items in S arrive exactly on plan, everything else random
    φ_i  = Shapley value of v      Σ_i φ_i = v(N) = E[L] − E[L | all items on plan]

Estimator: permutation sampling with common random numbers (one scenario matrix for every coalition) and
antithetic permutations (each permutation and its reverse). The item chains are simulated once; coalitions only
re-run the activity network downstream of the item that joined, with item ON_SITE finishes as inputs.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np

from ers.common.rng import make_rng
from ers.specialists.simulator.engine import forward
from ers.specialists.simulator.graph import Graph, as_inputs


@dataclass
class ShapleyResult:
    players: list[str]
    phi: np.ndarray
    ci95: np.ndarray            # (n, 2)
    v_all: float                # v(N)
    expected_loss: float        # E[L(X)]
    plan_loss: float            # E[L(X^N)]
    n_permutations: int
    n_scenarios: int


class CoalitionEvaluator:
    """E[L(X^S)] for many coalitions S at once, under common random numbers."""

    def __init__(self, g: Graph, D: np.ndarray, F: np.ndarray, players: Sequence[str], plan: Mapping[str, float],
                 target_off: float, cost_per_day: float):
        self.players = list(players)
        self.target, self.c = float(target_off), float(cost_per_day)
        onsite_ids = [g.nodes[g.item_onsite[i]].id for i in g.item_onsite]
        self.sub = as_inputs(g, onsite_ids)
        self.n = D.shape[0]
        # activity-network durations, by node id
        self.D_sub = np.zeros((self.n, self.sub.n), dtype=D.dtype)
        for j, nd in enumerate(self.sub.nodes):
            if nd.kind != "input":
                self.D_sub[:, j] = D[:, g.index[nd.id]]
        self.input_cols = {}  # item → column in sub graph (only items that feed the network)
        self.A = {}
        for i, j in g.item_onsite.items():
            nid = g.nodes[j].id
            if nid in self.sub.index:
                self.input_cols[i] = self.sub.index[nid]
                self.A[i] = F[:, j]
        self.plan = {i: float(plan[i]) for i in self.players}

    def losses(self, coalitions: Sequence[set[str]]) -> np.ndarray:
        """Mean loss for each coalition (len(coalitions),), evaluated in one batched forward pass."""
        C, n = len(coalitions), self.n
        inputs = {}
        for i, col in self.input_cols.items():
            base = np.tile(self.A[i], C)
            for k, S in enumerate(coalitions):
                if i in S:
                    base[k * n:(k + 1) * n] = self.plan[i]
            inputs[col] = base
        F, _ = forward(self.sub, np.tile(self.D_sub, (C, 1)), inputs=inputs, track=False)
        T = F[:, self.sub.energization].astype(np.float64).reshape(C, n)
        return (self.c * np.maximum(0.0, T - self.target)).mean(axis=1)


def _descendants(sub: Graph) -> dict[int, np.ndarray]:
    """For each input column, the topologically ordered nodes downstream of it (recomputed when it changes)."""
    succ: dict[int, list[int]] = {j: [] for j in range(sub.n)}
    for j in range(sub.n):
        for p in sub.pred_idx[j]:
            succ[int(p)].append(j)
    out = {}
    for j, nd in enumerate(sub.nodes):
        if nd.kind != "input":
            continue
        seen, stack = set(), list(succ[j])
        while stack:
            x = stack.pop()
            if x not in seen:
                seen.add(x)
                stack.extend(succ[x])
        out[j] = np.array(sorted(seen), dtype=np.int64)
    return out


def _recompute(sub: Graph, D: np.ndarray, F: np.ndarray, nodes: np.ndarray) -> None:
    """In-place forward pass over `nodes` only (topological order; no critical-path tracking)."""
    for j in nodes:
        nd = sub.nodes[j]
        pidx = sub.pred_idx[j]
        if pidx.size == 1:
            m = F[:, pidx[0]] + sub.pred_lag[j][0]
        elif pidx.size:
            m = (F[:, pidx] + sub.pred_lag[j][None, :]).max(axis=1)
        else:
            continue
        if nd.kind == "dur":
            if nd.earliest is not None:
                m = np.maximum(m, nd.earliest)
            F[:, j] = m + D[:, j]
        elif nd.kind == "anchor":
            F[:, j] = np.maximum(D[:, j], m)


def permutation_shapley(ev: CoalitionEvaluator, M: int = 200, seed: int = 0, antithetic: bool = True
                        ) -> ShapleyResult:
    """Permutation walks with incremental re-evaluation: adding item i re-runs only the nodes downstream of i."""
    players = ev.players
    n = len(players)
    base = float(ev.losses([set()])[0])
    plan_loss = float(ev.losses([set(players)])[0])
    if n == 0:
        return ShapleyResult([], np.zeros(0), np.zeros((0, 2)), base - plan_loss, base, plan_loss, 0, ev.n)
    sub = ev.sub
    desc = _descendants(sub)
    F0, _ = forward(sub, ev.D_sub, inputs={c: ev.A[i] for i, c in ev.input_cols.items()}, track=False)
    E = sub.energization

    def mean_loss(F: np.ndarray) -> float:
        return float((ev.c * np.maximum(0.0, F[:, E].astype(np.float64) - ev.target)).mean())

    rng = make_rng(seed)
    perms: list[np.ndarray] = []
    while len(perms) < M:
        p = rng.permutation(n)
        perms.append(p)
        if antithetic and len(perms) < M:
            perms.append(p[::-1].copy())
    M = len(perms)
    marg = np.zeros((M, n))
    for m, p in enumerate(perms):
        F = F0.copy()
        prev = base
        for step, k in enumerate(p):
            i = players[k]
            col = ev.input_cols.get(i)
            if col is None:          # item does not feed the energization network
                marg[m, k] = 0.0
                continue
            F[:, col] = ev.plan[i]
            _recompute(sub, ev.D_sub, F, desc[col])
            cur = mean_loss(F) if step < n - 1 else plan_loss
            marg[m, k] = prev - cur
            prev = cur
    phi = marg.mean(axis=0)
    if antithetic and M >= 4:
        pairs = marg[: M - M % 2].reshape(-1, 2, n).mean(axis=1)
        se = pairs.std(axis=0, ddof=1) / np.sqrt(len(pairs))
    else:
        se = marg.std(axis=0, ddof=1) / np.sqrt(M) if M > 1 else np.zeros(n)
    ci = np.stack([phi - 1.96 * se, phi + 1.96 * se], axis=1)
    return ShapleyResult(players, phi, ci, base - plan_loss, base, plan_loss, M, ev.n)


def exact_shapley(ev: CoalitionEvaluator) -> np.ndarray:
    """Enumeration over all 2^n coalitions (test oracle, n ≤ 10)."""
    players = ev.players
    n = len(players)
    if n > 10:
        raise ValueError("exact Shapley is for n ≤ 10")
    subsets = [frozenset(c) for r in range(n + 1) for c in itertools.combinations(players, r)]
    vals = dict(zip(subsets, ev.losses([set(s) for s in subsets]), strict=True))
    base = vals[frozenset()]
    phi = np.zeros(n)
    for k, i in enumerate(players):
        for S in subsets:
            if i in S:
                continue
            w = math.factorial(len(S)) * math.factorial(n - len(S) - 1) / math.factorial(n)
            phi[k] += w * ((base - vals[S | {i}]) - (base - vals[S]))
    return phi
