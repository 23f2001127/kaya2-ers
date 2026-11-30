from datetime import date

import numpy as np
import pytest

from ers.common import provenance as prov
from ers.common.dist import Dist
from ers.schema import Action
from ers.specialists.planner import approvals as AP
from ers.specialists.planner.evaluate import PlanEvaluator
from ers.specialists.planner.evoi import cost_matrix, evoi, plan_menu
from ers.specialists.planner.greedy import greedy
from ers.specialists.planner.milp import solve_milp
from ers.specialists.simulator.engine import forward, sample_durations
from ers.specialists.simulator.graph import ENERGIZATION, Node, compile_graph
from ers.state.repo import Repo

AS_OF = date(2026, 12, 1)
SRC = prov.doc("doc_cat_001", quote="offer")


def ln(median, sigma):
    return Dist("lognormal", {"mu": float(np.log(median)), "sigma": sigma})


def chain(iid, fab):
    return [Node(f"item:{iid}:FABRICATION", "dur", dist=fab, earliest=0.0, item_id=iid, stage="FABRICATION"),
            Node(f"item:{iid}:ON_SITE", "dur", dist=Dist("point", {"value": 0.0}),
                 preds=[(f"item:{iid}:FABRICATION", 0.0)], item_id=iid, stage="ON_SITE")]


def energ(items):
    return Node(ENERGIZATION, "dur", dist=Dist("point", {"value": 0.0}),
                preds=[(f"item:{i}:ON_SITE", 0.0) for i in items], activity_id="ms_energization")


def expedite(aid, item, days, cost, p=1.0, group=None):
    return Action(action_id=aid, kind="EXPEDITE", item_id=item, stage="FABRICATION", cost=cost,
                  effect={"stage": "FABRICATION", "days_saved": days, "p_success": p, "min_fraction": 0.1},
                  source=SRC, exclusive_group=group or f"{item}:FABRICATION")


def evaluator(nodes, target, c=10_000.0, n=300, seed=0):
    g = compile_graph(nodes, AS_OF)
    return PlanEvaluator(g, sample_durations(g, n, seed), target, c, seed + 1)


def test_greedy_picks_obviously_best_single_action():
    ev = evaluator(chain("C", ln(200, 0.02)) + [energ(["C"])], target=150)
    acts = [expedite("small", "C", 10, 5000, group="g1"), expedite("big", "C", 50, 6000, group="g2")]
    res = greedy(ev, acts, budget=None)
    assert [a.action_id for a in res.actions][0] == "big"


def test_milp_finds_parallel_paths_combo_greedy_misses():
    nodes = chain("A", ln(200, 0.02)) + chain("B", ln(200, 0.02)) + [energ(["A", "B"])]
    ev = evaluator(nodes, target=150)
    acts = [expedite("exp_A", "A", 60, 50_000), expedite("exp_B", "B", 60, 50_000)]
    gr = greedy(ev, acts, budget=None)
    assert gr.actions == []                       # each alone does nothing: the other path still binds
    m = solve_milp(ev, [], acts, budget=None, time_limit=30)
    assert m.optimal and sorted(m.action_ids) == ["exp_A", "exp_B"]
    both = ev.evaluate(acts).expected
    assert both < ev.evaluate([]).expected
    assert m.objective == pytest.approx(both, rel=1e-6, abs=1.0)
    # budget only allows one → choosing nothing is optimal
    m2 = solve_milp(ev, [], acts, budget=60_000, time_limit=30)
    assert m2.action_ids == []


def test_exclusive_groups_and_budget_respected():
    ev = evaluator(chain("A", ln(200, 0.05)) + [energ(["A"])], target=100)
    acts = [expedite("e30", "A", 30, 1000, group="A:FAB"), expedite("e60", "A", 60, 2000, group="A:FAB")]
    m = solve_milp(ev, [], acts, budget=None, time_limit=30)
    assert len(m.action_ids) == 1 and m.action_ids == ["e60"]
    gr = greedy(ev, acts, budget=None)
    assert len(gr.actions) == 1
    gr_b = greedy(ev, acts, budget=1500)
    assert [a.action_id for a in gr_b.actions] == ["e30"]


def test_out_of_sample_cost_not_below_in_sample():
    diffs = []
    for seed in range(5):
        rng = np.random.default_rng(seed)
        items = [f"I{k}" for k in range(6)]
        nodes = [n for i in items for n in chain(i, ln(100, 0.25))] + [energ(items)]
        acts = [expedite(f"x{k}", items[k], float(rng.uniform(5, 30)), float(rng.uniform(2e4, 6e4)),
                         p=float(rng.uniform(0.3, 0.9))) for k in range(6)]
        ev_in = evaluator(nodes, target=110, n=60, seed=seed)
        chosen = greedy(ev_in, acts, budget=None)
        ev_out = evaluator(nodes, target=110, n=20_000, seed=1000 + seed)
        diffs.append(ev_out.evaluate(chosen.actions).expected - chosen.expected_after)
    assert np.mean(diffs) > 0


def test_evoi_zero_with_slack_positive_when_answer_flips_decision():
    nodes = (chain("X", ln(50, 0.2)) + chain("Y", ln(200, 0.35)) + [energ(["X", "Y"])])
    ev = evaluator(nodes, target=200, c=20_000.0, n=4000)
    acts = [expedite("exp_X", "X", 20, 5e4), expedite("exp_Y", "Y", 40, 6.0e5, p=1.0)]
    base = greedy(ev, acts, budget=None).actions
    menu = plan_menu(base, acts, [], None)
    keys = [tuple(sorted(a.action_id for a in m)) for m in menu]
    C = cost_matrix(ev, menu, [])
    F, _ = forward(ev.g, ev.D, track=False)
    rx = evoi(C, F[:, ev.g.item_onsite["X"]], 0.0, 0.02, 0.5, 64, 1, "X", keys)
    ry = evoi(C, F[:, ev.g.item_onsite["Y"]], 0.0, 0.02, 0.5, 64, 1, "Y", keys)
    assert rx.evoi == pytest.approx(0.0, abs=1.0) and rx.flips == 0
    assert ry.evoi > 1e4 and ry.flips > 0


def test_double_approval_commits_once():
    repo = Repo(":memory:")
    a = expedite("exp_A", "A", 30, 1000)
    apr = AP.approval_id("p", "plan1", a.action_id)
    AP.register_pending(repo, "p", {apr: a}, "plan1")
    r1, c1 = AP.approve(repo, "p", apr, "pm", "APPROVE", "k1")
    r2, c2 = AP.approve(repo, "p", apr, "pm", "APPROVE", "k1")
    r3, c3 = AP.approve(repo, "p", apr, "pm", "APPROVE", "k2")
    assert c1 is not None and c2 is None and c3 is None
    assert r2.replayed and not r1.replayed
    assert [x.action_id for x in AP.committed_actions(repo, "p")] == ["exp_A"]


def test_recommend_recovery_on_generated_world(world_inputs):
    from ers.specialists.planner import service as S5
    p, items, acts, beliefs, fm, rm, cat = world_inputs
    repo = Repo(":memory:")
    env = S5.recommend_recovery(p, beliefs, acts, cat, items=items, forecaster=fm, reliability=rm, seed=3, repo=repo)
    plan = env.result
    ids = {a.action_id for a in cat}
    assert all(c.action_id in ids for c in plan.chosen)          # rule 5: catalog only
    assert plan.total_cost <= p.recovery_budget
    assert plan.expected_cost_after <= plan.expected_cost_before + 1e-6
    for c in plan.chosen:
        assert c.provenance[0].source_type == "DOCUMENT" and c.rationale.startswith(
            ("Expedite", "Air-freight", "Re-source", "Resequence", "Temporary"))
    if plan.chosen:
        assert env.needs_human and "approval" in env.human_reason
        apr = plan.chosen[0].approval_id
        a1 = S5.approve_action(apr, "pm", "APPROVE", "key-1", repo=repo, project_id=p.project_id)
        a2 = S5.approve_action(apr, "pm", "APPROVE", "key-1", repo=repo, project_id=p.project_id)
        assert not a1.result.replayed and a2.result.replayed
        assert len(AP.committed_actions(repo, p.project_id)) == 1
