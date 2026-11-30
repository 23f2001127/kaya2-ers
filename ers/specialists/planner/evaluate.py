"""Evaluate action sets on a fixed scenario matrix (common random numbers) and out of sample (T3.5.4, MD §7.5.3).

Per-scenario cost of a plan A:  c·max(0, T_E − D) + temp-power rental(A)  +  Σ_{a∈A} cost(a)
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from ers.schema import Action
from ers.specialists.planner.effects import apply_actions
from ers.specialists.simulator.engine import forward
from ers.specialists.simulator.graph import Graph


@dataclass
class PlanEval:
    action_ids: tuple[str, ...]
    per_scenario: np.ndarray       # delay loss + rental + fixed action costs, per scenario
    T_E: np.ndarray
    fixed_cost: float

    @property
    def expected(self) -> float:
        return float(self.per_scenario.mean())

    @property
    def expected_loss(self) -> float:
        return float(self.per_scenario.mean() - self.fixed_cost)


class PlanEvaluator:
    """E[cost | A] for many action sets, all on the same scenarios and the same per-action random draws."""

    def __init__(self, g: Graph, D: np.ndarray, target_off: float, cost_per_day: float, seed: int):
        self.g, self.D = g, D
        self.target, self.c, self.seed = float(target_off), float(cost_per_day), int(seed)
        self._structural: dict = {}
        self._memo: dict[tuple[str, ...], PlanEval] = {}

    @property
    def n(self) -> int:
        return self.D.shape[0]

    def evaluate(self, actions: Sequence[Action]) -> PlanEval:
        key = tuple(sorted(a.action_id for a in actions))
        if key in self._memo:
            return self._memo[key]
        if actions:
            ap = apply_actions(self.g, self.D, actions, self.seed, self._structural)
            g, D, cost_fn = ap.graph, ap.D, ap.cost_fn
        else:
            g, D, cost_fn = self.g, self.D, None
        F, _ = forward(g, D, track=False)
        T = F[:, g.energization].astype(np.float64)
        per = self.c * np.maximum(0.0, T - self.target)
        if cost_fn is not None:
            per = per + cost_fn(F)
        fixed = float(sum(a.cost for a in actions))
        out = PlanEval(key, per + fixed, T, fixed)
        self._memo[key] = out
        return out


def paired_win_rate(a: PlanEval, b: PlanEval) -> float:
    """Fraction of scenarios where plan a costs less than plan b (ties count half)."""
    return float(np.mean(a.per_scenario < b.per_scenario) + 0.5 * np.mean(a.per_scenario == b.per_scenario))


def mean_ci(x: np.ndarray) -> tuple[float, float]:
    m, se = float(x.mean()), float(x.std(ddof=1) / np.sqrt(x.size)) if x.size > 1 else 0.0
    return m - 1.96 * se, m + 1.96 * se
