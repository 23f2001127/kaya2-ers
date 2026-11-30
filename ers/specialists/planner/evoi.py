"""Chase planner: expected value of information of a vendor call (T3.5.5, MD §7.5.4).

    V0 = min_A E[cost | A]                       over a menu of plans around the current best plan A0
    For a call about item i:  R simulated answers y_r ("what the vendor would say"):
        truth A ~ current belief (a scenario), promise y = A − b·h − σ·sqrt(h)·ε   (vendor's reliability, h = A)
        posterior over scenarios: w_s ∝ p(y_r | A_s)     (Bayes update on the common scenario set)
        V_r = min_A Σ_s w_s · cost_s(A)
    EVOI = V0 − (1/R) Σ_r V_r, estimated per answer as Σ_s w_s·(cost_s(A0) − cost_s(A_r)) ≥ 0 (zero unless the
    answer changes the decision), with a Monte Carlo 95% CI over the answers.

The menu is {A0, A0 ± one feasible action, ∅}: re-optimizing within it after each answer is the greedy step the MD
describes, done exactly on shared scenarios so the comparison has no simulation noise between plans.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from ers.common.rng import make_rng
from ers.schema import Action
from ers.specialists.planner.evaluate import PlanEvaluator
from ers.specialists.planner.greedy import feasible

MIN_SD_DAYS = 5.0


@dataclass
class EvoiResult:
    item_id: str
    evoi: float
    ci95: tuple[float, float]
    flips: int
    alt_plans: dict[tuple[str, ...], int]
    n_answers: int


def plan_menu(base: Sequence[Action], candidates: Sequence[Action], fixed: Sequence[Action], budget: float | None
              ) -> list[list[Action]]:
    menu = [list(base), []]
    for a in candidates:
        if feasible(a, list(fixed) + list(base), budget):
            menu.append(list(base) + [a])
    for a in base:
        menu.append([b for b in base if b.action_id != a.action_id])
    seen, out = set(), []
    for m in menu:
        key = tuple(sorted(a.action_id for a in m))
        if key not in seen:
            seen.add(key)
            out.append(m)
    return out


def cost_matrix(ev: PlanEvaluator, menu: Sequence[Sequence[Action]], fixed: Sequence[Action]) -> np.ndarray:
    return np.stack([ev.evaluate(list(fixed) + list(m)).per_scenario for m in menu])


def evoi(C: np.ndarray, arrival: np.ndarray, bias: float, bias_sd: float, sigma: float, R: int, seed: int,
         item_id: str, menu_keys: Sequence[tuple[str, ...]]) -> EvoiResult:
    """C[plan, scenario] costs; arrival[scenario] = item's arrival (days after as_of) under the current belief."""
    rng = make_rng(seed)
    n = C.shape[1]
    means = C.mean(axis=1)
    p0 = int(np.argmin(means))
    h_all = np.maximum(arrival.astype(np.float64), 1.0)
    sd_all = np.sqrt(sigma**2 * h_all + (bias_sd * h_all) ** 2 + MIN_SD_DAYS**2)
    vals, flips, alts = [], 0, {}
    for _ in range(R):
        s = int(rng.integers(n))
        h = h_all[s]
        y = arrival[s] - bias * h - sd_all[s] * rng.standard_normal()
        # likelihood of this promise under each scenario's truth
        z = (y - (arrival - bias * h_all)) / sd_all
        logw = -0.5 * z * z - np.log(sd_all)
        w = np.exp(logw - logw.max())
        w /= w.sum()
        post = C @ w
        p = int(np.argmin(post))
        # gain from re-deciding under this answer; E_r[post[p0]] = V0, so E_r[gain] = V0 − E_r[V_r]
        vals.append(float(post[p0] - post[p]))
        if p != p0:
            flips += 1
            alts[menu_keys[p]] = alts.get(menu_keys[p], 0) + 1
    d = np.array(vals)
    est = float(d.mean())
    se = float(d.std(ddof=1) / np.sqrt(R)) if R > 1 else 0.0
    return EvoiResult(item_id, est, (est - 1.96 * se, est + 1.96 * se), flips, alts, R)
