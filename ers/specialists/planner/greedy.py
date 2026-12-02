"""Stage A: greedy action selection with common random numbers (T3.5.2, MD §7.5.3).

    A = ∅
    repeat: gain(a) = E[L | A] − E[L | A ∪ {a}] − cost(a)  for feasible a (budget, exclusive groups)
            pick a* = argmax gain; stop if gain(a*) ≤ 0
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from ers.schema import Action
from ers.specialists.planner.evaluate import PlanEvaluator


@dataclass
class GreedyStep:
    action: Action
    gain: float                # net of cost
    loss_reduction: float      # E[L] reduction attributable in greedy order (gross)


@dataclass
class GreedyResult:
    steps: list[GreedyStep] = field(default_factory=list)
    expected_before: float = 0.0
    expected_after: float = 0.0

    @property
    def actions(self) -> list[Action]:
        return [s.action for s in self.steps]


def feasible(a: Action, chosen: Sequence[Action], budget: float | None) -> bool:
    if any(c.action_id == a.action_id for c in chosen):
        return False
    if a.exclusive_group and any(c.exclusive_group == a.exclusive_group for c in chosen):
        return False
    spent = sum(c.cost for c in chosen)
    return budget is None or spent + a.cost <= budget + 1e-6


def greedy(ev: PlanEvaluator, candidates: Sequence[Action], budget: float | None,
           fixed: Sequence[Action] = (), max_steps: int = 50) -> GreedyResult:
    chosen: list[Action] = []
    base = ev.evaluate(list(fixed))
    res = GreedyResult(expected_before=base.expected)
    cur = base
    for _ in range(max_steps):
        best, best_val = None, None
        for a in candidates:
            if not feasible(a, list(fixed) + chosen, budget):
                continue
            val = ev.evaluate(list(fixed) + chosen + [a])
            if best_val is None or val.expected < best_val.expected - 1e-9 or (
                    abs(val.expected - best_val.expected) <= 1e-9 and a.action_id < best.action_id):
                best, best_val = a, val
        if best is None or cur.expected - best_val.expected <= 0:
            break
        res.steps.append(GreedyStep(best, cur.expected - best_val.expected, cur.expected_loss - best_val.expected_loss))
        chosen.append(best)
        cur = best_val
    res.expected_after = cur.expected
    return res
