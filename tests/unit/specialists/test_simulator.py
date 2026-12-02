import time
from datetime import date, timedelta

import numpy as np
import pytest
from scipy import stats

from ers.common.dist import Dist
from ers.specialists.simulator import service as S4
from ers.specialists.simulator.engine import critical_mask, forward, sample_durations
from ers.specialists.simulator.graph import ENERGIZATION, Node, compile_graph
from ers.specialists.simulator.metrics import criticality
from ers.specialists.simulator.shapley import CoalitionEvaluator, exact_shapley, permutation_shapley

AS_OF = date(2026, 12, 1)


def ln(median, sigma):
    return Dist("lognormal", {"mu": float(np.log(median)), "sigma": sigma})


def pt(v):
    return Dist("point", {"value": float(v)})


def item(iid, dist, preds=(), factors=None):
    return Node(f"item:{iid}:ON_SITE", "dur", dist=dist, preds=[(p, 0.0) for p in preds], earliest=0.0,
                factors=factors or {}, item_id=iid, stage="ON_SITE")


def act(aid, dist, preds=(), earliest=None):
    return Node(aid, "dur", dist=dist, preds=[(p, 0.0) for p in preds], earliest=earliest, activity_id=aid)


def test_deterministic_toy_graph():
    g = compile_graph([
        item("A", pt(30)), item("B", pt(50)),
        act("instA", pt(5), ["item:A:ON_SITE"]), act("instB", pt(2), ["item:B:ON_SITE"]),
        act("con", pt(40), earliest=0.0),
        act(ENERGIZATION, pt(10), ["instA", "instB", "con"]),
    ], AS_OF)
    D = sample_durations(g, 4, 0)
    F, arg = forward(g, D)
    assert np.allclose(F[:, g.energization], 62.0)  # max(35, 52, 40) + 10
    crit = criticality(g, critical_mask(g, arg))
    assert crit["B"] == 1.0 and crit["A"] == 0.0


def test_copula_keeps_marginals_and_widens_series_tail():
    f = {"fac:F1": 0.6}
    nodes = [item("A", ln(100, 0.3), factors=f), item("B", ln(100, 0.3), ["item:A:ON_SITE"], factors=f),
             act(ENERGIZATION, pt(0), ["item:B:ON_SITE"])]
    g = compile_graph(nodes, AS_OF)
    Di = sample_durations(g, 20000, 1, independent=True)
    Dc = sample_durations(g, 20000, 2, independent=False)
    for j in g.uncertain_idx():
        assert stats.ks_2samp(Di[:, j], Dc[:, j]).pvalue > 0.01
    Ti = forward(g, Di, track=False)[0][:, g.energization]
    Tc = forward(g, Dc, track=False)[0][:, g.energization]
    assert np.quantile(Tc, 0.9) > np.quantile(Ti, 0.9) + 5


def _shapley_graph(n=6, seed=3):
    rng = np.random.default_rng(seed)
    nodes = []
    for k in range(n):
        nodes.append(item(f"I{k}", ln(rng.uniform(60, 100), rng.uniform(0.1, 0.4))))
        nodes.append(act(f"inst{k}", pt(3), [f"item:I{k}:ON_SITE"]))
    nodes.append(act("L2a", pt(5), [f"inst{k}" for k in range(n // 2)]))
    nodes.append(act("L2b", pt(5), [f"inst{k}" for k in range(n // 2, n)]))
    nodes.append(act(ENERGIZATION, pt(1), ["L2a", "L2b"]))
    return compile_graph(nodes, AS_OF)


def _evaluator(g, n_scen=3000, target=95.0, plan=None):
    D = sample_durations(g, n_scen, 7)
    F, _ = forward(g, D, track=False)
    players = sorted(g.item_onsite)
    plan = plan or {i: float(np.median(F[:, g.item_onsite[i]])) for i in players}
    return CoalitionEvaluator(g, D, F, players, plan, target, 1000.0)


def test_exact_vs_permutation_shapley_and_efficiency():
    ev = _evaluator(_shapley_graph())
    exact = exact_shapley(ev)
    est = permutation_shapley(ev, M=400, seed=1)
    tol = np.maximum(est.ci95[:, 1] - est.phi, 1e-6) * 1.5 + 0.02 * np.abs(exact).max()
    assert np.all(np.abs(est.phi - exact) <= tol), (est.phi, exact)
    assert abs(est.phi.sum() - est.v_all) <= 0.01 * abs(est.v_all)
    assert abs(exact.sum() - est.v_all) <= 0.01 * abs(est.v_all)


def test_criticality_vs_shapley_counterexample():
    # path 1: a fixed 100-day activity then item B (a 1-day, near-certain item) → B is almost always critical
    # path 2: item A, usually early but with a fat tail → rarely critical, yet it owns the delay cost
    g = compile_graph([
        act("prep", pt(100), earliest=0.0),
        item("B", ln(1.0, 0.01), ["prep"]),
        item("A", ln(70, 0.25)),
        act(ENERGIZATION, pt(0), ["item:A:ON_SITE", "item:B:ON_SITE"]),
    ], AS_OF)
    D = sample_durations(g, 5000, 11)
    F, arg = forward(g, D)
    crit = criticality(g, critical_mask(g, arg))
    ev = CoalitionEvaluator(g, D, F, ["A", "B"], {"A": 70.0, "B": 101.0}, 101.0, 1000.0)
    sh = permutation_shapley(ev, M=50, seed=0)
    phi = dict(zip(sh.players, sh.phi, strict=True))
    assert crit["B"] > 0.85 and crit["A"] < 0.15
    assert phi["A"] > 0.95 * sh.v_all and abs(phi["B"]) < 0.05 * sh.v_all


@pytest.mark.perf
def test_main_run_performance():
    rng = np.random.default_rng(0)
    nodes = []
    for k in range(70):
        prev = None
        for s in range(5):
            nid = f"item:I{k}:S{s}" if s < 4 else f"item:I{k}:ON_SITE"
            nodes.append(Node(nid, "dur", dist=ln(rng.uniform(5, 200), 0.3), preds=[(prev, 0.0)] if prev else [],
                              earliest=None if prev else 0.0, factors={f"fac:F{k % 7}": 0.4, "cmdty:C": 0.25},
                              item_id=f"I{k}", stage="ON_SITE" if s == 4 else "FABRICATION"))
            prev = nid
        nodes.append(act(f"inst{k}", ln(10, 0.2), [prev]))
    for h in range(4):
        nodes.append(act(f"L{h}", ln(20, 0.2), [f"inst{k}" for k in range(h, 70, 4)]))
    nodes.append(act(ENERGIZATION, pt(0), [f"L{h}" for h in range(4)]))
    g = compile_graph(nodes, AS_OF)
    assert g.n >= 400
    t = time.perf_counter()
    D = sample_durations(g, 10_000, 0)
    forward(g, D)
    assert time.perf_counter() - t < 2.0


def test_service_on_generated_world(world_inputs):
    p, items, acts, beliefs = world_inputs[:4]
    s = {"n_scenarios": 4000, "shapley_scenarios": 1000, "shapley_permutations": 40, "seed": 5}
    env = S4.simulate_energization(p, beliefs, acts, s, items=items)
    r = env.result
    assert 0 <= r.p_on_time <= 1 and env.provenance
    assert r.quantile_dates["p10"] <= r.quantile_dates["p50"] <= r.quantile_dates["p90"]
    assert r.cvar90_delay_cost >= r.expected_delay_cost
    assert all(ir.provenance for ir in r.item_risk)
    total = sum(ir.shapley_cost for ir in r.item_risk)
    assert total == pytest.approx(r.expected_delay_cost - r.plan_delay_cost, rel=0.1)
    # same seed → same answer
    again = S4.simulate_energization(p, beliefs, acts, s, items=items).result
    assert again.expected_delay_cost == r.expected_delay_cost
    # what-if: the top risk owner arriving 30 days later can only hurt
    top = r.item_risk[0].item_id
    w = S4.what_if(p, beliefs, acts, {top: 30}, {**s, "shapley": False}, items=items).result
    assert w.expected_delay_cost >= r.expected_delay_cost
    assert w.quantile_dates["p50"] >= r.quantile_dates["p50"] - timedelta(days=1)
