"""Decision policies compared in E3/E5, all restricted to the project's catalog and budget.

* B1 "tracker": expedite (or air-freight) the single item whose vendor-promised arrival is latest against its
  required-on-job date (the spreadsheet heuristic, MD §10).
* B2 "criticality": the same for the single item with the highest criticality index.
* B3 "spend the budget": buy duration actions item by item in tracker order until the budget is gone.
* ERS greedy / MILP / chosen: the planner's own solutions (chosen = best of the two out of sample).
* hindsight: the best plan of up to 3 catalog actions on the TRUE future (an upper bound nobody can reach).
"""

from __future__ import annotations

import itertools
from dataclasses import replace

from ers.eval.base import ERSRun
from ers.eval.truth import TrueWorld
from ers.schema import Action, ItemBelief, StageBelief
from ers.schema.core import Stage

DURATION_KINDS = ("EXPEDITE", "AIR_FREIGHT")


def fill(order: list[str], catalog: list[Action], budget: float) -> list[str]:
    """Buy each ranked item's duration actions (expedite first) while they fit the budget."""
    chosen, spent, groups = [], 0.0, set()
    by_item: dict[str, list[Action]] = {}
    for a in catalog:
        if a.kind in DURATION_KINDS and a.item_id:
            by_item.setdefault(a.item_id, []).append(a)
    for item in order:
        for a in sorted(by_item.get(item, []), key=lambda a: (DURATION_KINDS.index(a.kind), a.cost)):
            if a.exclusive_group and a.exclusive_group in groups:
                continue
            if spent + a.cost <= budget + 1e-6:
                chosen.append(a.action_id)
                spent += a.cost
                if a.exclusive_group:
                    groups.add(a.exclusive_group)
    return chosen


def first_actionable(order: list[str], catalog: list[Action], budget: float) -> list[str]:
    """The ranked list's first item that has an affordable duration action: buy that item's actions only."""
    items = {a.item_id for a in catalog if a.kind in DURATION_KINDS and a.item_id and a.cost <= budget + 1e-6}
    for item in order:
        if item in items:
            return fill([item], catalog, budget)
    return []


def tracker_order(run: ERSRun) -> list[str]:
    st = run.inputs.state
    latest = {}
    for e in sorted(st.events, key=lambda e: (e.stated_at, e.event_id)):
        if e.event_type == "PROMISE" and e.stage == Stage.ON_SITE and e.item_id and e.promised_date:
            latest[e.item_id] = e.promised_date
    late = {}
    for it in st.items:
        rec = it.stage_record(Stage.ON_SITE)
        if rec is not None and rec.status == "COMPLETE":
            continue
        exp = latest.get(it.item_id) or (rec.planned_finish if rec else None)
        if exp is not None:
            late[it.item_id] = (exp - it.roj_date).days
    return sorted(late, key=lambda i: (-late[i], i))


def criticality_order(run: ERSRun) -> list[str]:
    return [r.item_id for r in sorted(run.result.risk.item_risk, key=lambda r: (-r.criticality_index, r.item_id))]


def ers_solutions(run: ERSRun, beliefs: list[ItemBelief] | None = None) -> dict[str, list[str]]:
    """greedy, milp (may be empty if infeasible/none), chosen (the planner's out-of-sample pick)."""
    from ers.specialists.planner import service as S5
    from ers.specialists.simulator import service as S4
    st, inp, cfg = run.inputs.state, run.inputs, run.cfg
    beliefs = beliefs if beliefs is not None else inp.beliefs
    s = replace(S4.SimSettings.from_any(inp.sim), shapley=False, seed=cfg.seed)
    cat, _ = S5.prepare_alt_sources(st.catalog, st.items, st.project.as_of, inp.forecaster, inp.reliability,
                                    cfg.seed)
    cands = [a for a in cat if a.kind != "CHASE"]
    gr, milp_plan, *_ = S5.optimize(st.project, beliefs, st.activities, cands, st.project.recovery_budget, [], s,
                                    cfg.seed, cfg.planner)
    plan = S5.recommend_recovery(st.project, beliefs, st.activities, st.catalog, items=st.items, settings=inp.sim,
                                 seed=cfg.seed, forecaster=inp.forecaster, reliability=inp.reliability,
                                 planner_overrides=cfg.planner).result
    return {"greedy": [a.action_id for a in gr.actions],
            "milp": [a.action_id for a in milp_plan] if milp_plan is not None else [a.action_id for a in gr.actions],
            "chosen": [c.action_id for c in plan.chosen]}


def hindsight(tw: TrueWorld, budget: float, max_size: int = 3) -> tuple[list[str], float]:
    """Best catalog subset (≤ max_size, within budget, respecting exclusive groups) on the true future."""
    acts = [a for a in tw.catalog.values() if a.kind != "CHASE"]
    best, best_cost = [], tw.outcome([]).total
    for k in range(1, max_size + 1):
        for combo in itertools.combinations(acts, k):
            if sum(a.cost for a in combo) > budget + 1e-6:
                continue
            groups = [a.exclusive_group for a in combo if a.exclusive_group]
            if len(groups) != len(set(groups)):
                continue
            c = tw.outcome(list(combo)).total
            if c < best_cost - 1e-6:
                best, best_cost = [a.action_id for a in combo], c
    return best, best_cost


def answered_beliefs(run: ERSRun, tw: TrueWorld, items: list[str]) -> list[ItemBelief]:
    """Beliefs after honest answers: each called item's remaining stages become its true durations."""
    from ers.eval.truth import _point
    out = []
    for b in run.inputs.beliefs:
        if b.item_id not in items:
            out.append(b)
            continue
        done, rem, _ = tw.true_chain(b.item_id)
        out.append(b.model_copy(update={
            "completed": done,
            "remaining": [StageBelief(stage=Stage(s), duration=_point(v), sources=["INPUT"]) for s, v in rem.items()],
            "confidence": 1.0}))
    return out


def open_items(tw: TrueWorld) -> list[str]:
    """Awarded items not yet on site at as_of (the ones a call could be about)."""
    from datetime import date
    return [i for i, ti in tw.t.items.items() if ti["awarded"] and date.fromisoformat(ti["actual"]["ON_SITE"]) > tw.as_of]
