"""E4 Attribution sanity: is the Shapley split right? (MD §10)

1. Estimator vs exact: on held-out worlds, the top items (n ≤ 8) are players; exact enumeration over all 2^n
   coalitions (same scenarios) is compared with the production estimator (permutations, antithetic, CRN).
   Reported: share of players whose exact value lies in the estimator's 95% CI; efficiency Σφ vs v(N).
2. Criticality is not cost: a two-item counterexample where the item on the critical path most often owns the
   least delay cost; plus, across the real projects, how often the top item by criticality differs from the top
   item by Shapley cost.

Pass bar: exact within the CI; Σφ within 1% of v(N).
"""

from __future__ import annotations

import numpy as np

from ers.eval.common import (
    md_table,
    money,
    ok_results,
    out_dir,
    parse_seeds,
    plt_style,
    run_seeds,
    verdict,
    world,
    write_report,
)

NAME = "e4"
N_PLAYERS = 8


def per_seed(seed: int) -> dict:
    from ers.common.dates import to_offset
    from ers.eval.base import ers_run
    from ers.schema.core import Stage
    from ers.specialists.simulator import service as S4
    from ers.specialists.simulator.shapley import CoalitionEvaluator, exact_shapley, permutation_shapley
    w = world(seed)
    run = ers_run(w, "fast", chases=False)
    st, inp = run.inputs.state, run.inputs
    s = S4.SimSettings.from_any({**inp.sim, "shapley": False, "n_scenarios": 2000})
    sim, _ = S4.run_sim(st.project, inp.beliefs, st.activities, s, track=False)
    g = sim.graph
    ranked = [r.item_id for r in run.result.risk.item_risk if r.item_id in g.item_onsite
              and g.nodes[g.item_onsite[r.item_id]].kind != "fixed"]
    players = ranked[:N_PLAYERS]
    plans = {}
    for it in st.items:
        rec = it.stage_record(Stage.ON_SITE)
        if rec is not None and rec.planned_finish is not None:
            plans[it.item_id] = to_offset(rec.planned_finish, st.project.as_of)
    plan = {i: plans.get(i, float(np.median(sim.F[:, g.item_onsite[i]]))) for i in players}
    ev = CoalitionEvaluator(g, sim.D, sim.F, players, plan, sim.target_off, sim.cost_per_day)
    exact = exact_shapley(ev)
    est = permutation_shapley(ev, 200, seed, antithetic=True)
    v_all = est.v_all
    risk = run.result.risk.item_risk
    top_ci = max(risk, key=lambda r: r.criticality_index).item_id
    top_phi = max(risk, key=lambda r: r.shapley_cost).item_id
    return {"seed": seed, "players": players, "exact": exact.tolist(), "estimate": est.phi.tolist(),
            "ci95": est.ci95.tolist(), "v_all": v_all, "sum_exact": float(exact.sum()),
            "sum_estimate": float(est.phi.sum()), "top_by_criticality": top_ci, "top_by_shapley": top_phi,
            "n_items_with_cost": sum(1 for r in risk if r.shapley_cost > 1000), "stress": stress_network(seed)}


def stress_network(seed: int, n_items: int = N_PLAYERS, n_scen: int = 3000) -> dict:
    """8 items with comparable arrivals feed two halls; energization waits for both. Target = median finish, plan =
    each item's P25 arrival, so every item matters and coalitions interact (a hard case for the estimator)."""
    from datetime import date

    from ers.common.dist import Dist
    from ers.specialists.simulator.engine import forward, sample_durations
    from ers.specialists.simulator.graph import ENERGIZATION, Node, compile_graph
    from ers.specialists.simulator.shapley import CoalitionEvaluator, exact_shapley, permutation_shapley
    rng = np.random.default_rng(seed)
    nodes = []
    for k in range(n_items):
        dist = Dist("lognormal", {"mu": float(np.log(rng.uniform(70, 100))), "sigma": float(rng.uniform(0.1, 0.4))})
        nodes.append(Node(f"item:I{k}:ON_SITE", "dur", dist=dist, earliest=0.0,
                          factors={"fac:F1": 0.4} if k % 2 else {}, item_id=f"I{k}", stage="ON_SITE"))
        nodes.append(Node(f"inst{k}", "dur", dist=Dist("point", {"value": 3.0}),
                          preds=[(f"item:I{k}:ON_SITE", 0.0)], activity_id=f"inst{k}"))
    half = n_items // 2
    nodes.append(Node("L2a", "dur", dist=Dist("point", {"value": 5.0}),
                      preds=[(f"inst{k}", 0.0) for k in range(half)], activity_id="L2a"))
    nodes.append(Node("L2b", "dur", dist=Dist("point", {"value": 5.0}),
                      preds=[(f"inst{k}", 0.0) for k in range(half, n_items)], activity_id="L2b"))
    nodes.append(Node(ENERGIZATION, "dur", dist=Dist("point", {"value": 1.0}), preds=[("L2a", 0.0), ("L2b", 0.0)],
                      activity_id=ENERGIZATION))
    g = compile_graph(nodes, date(2026, 12, 1))
    D = sample_durations(g, n_scen, seed)
    F, _ = forward(g, D, track=False)
    players = sorted(g.item_onsite)
    plan = {i: float(np.quantile(F[:, g.item_onsite[i]], 0.25)) for i in players}
    target = float(np.median(F[:, g.energization]))
    ev = CoalitionEvaluator(g, D, F, players, plan, target, 250_000.0)
    exact = exact_shapley(ev)
    est = permutation_shapley(ev, 200, seed, antithetic=True)
    return {"players": players, "exact": exact.tolist(), "estimate": est.phi.tolist(), "ci95": est.ci95.tolist(),
            "v_all": est.v_all, "sum_exact": float(exact.sum()), "sum_estimate": float(est.phi.sum())}


def counterexample(n: int = 20000, seed: int = 7) -> dict:
    """Two items feed energization (finish = max of arrivals). Target day 100, $250k/day.
    A: always a little late (≈ day 102 ± 2), so it is on the critical path whenever B is on time.
    B: on time 90% of the time (day 80), but 10% of the time it arrives on day 160."""
    rng = np.random.default_rng(seed)
    A = rng.normal(102, 2, n)
    B = np.where(rng.random(n) < 0.1, 160.0, 80.0)
    plan = {"A": 95.0, "B": 80.0}
    target, c = 100.0, 250_000.0

    def loss(fix: set[str]) -> float:
        a = np.full(n, plan["A"]) if "A" in fix else A
        b = np.full(n, plan["B"]) if "B" in fix else B
        return float((c * np.maximum(0.0, np.maximum(a, b) - target)).mean())
    v0, vA, vB, vAB = loss(set()), loss({"A"}), loss({"B"}), loss({"A", "B"})
    phiA = 0.5 * ((v0 - vA) + (vB - vAB))
    phiB = 0.5 * ((v0 - vB) + (vA - vAB))
    return {"criticality": {"A": float(np.mean(A >= B)), "B": float(np.mean(B > A))},
            "shapley": {"A": phiA, "B": phiB}, "expected_loss": v0,
            "story": "A is critical in ~90% of futures but owns little cost; B is rarely critical but owns most of it."}


def _compare(cases: list[dict]) -> dict:
    inside, n_pl, rel_err, eff_ex, eff_est, nontrivial = 0, 0, [], [], [], 0
    for r in cases:
        ex, es, ci = np.array(r["exact"]), np.array(r["estimate"]), np.array(r["ci95"])
        inside += int(np.sum((ex >= ci[:, 0] - 1e-6) & (ex <= ci[:, 1] + 1e-6)))
        n_pl += len(ex)
        nontrivial += int(np.sum(np.abs(ex) > 1e-6 * max(abs(r["v_all"]), 1.0)))
        if abs(r["v_all"]) > 0:
            rel_err.append(float(np.abs(es - ex).sum() / abs(r["v_all"])))
            eff_ex.append(abs(r["sum_exact"] - r["v_all"]) / abs(r["v_all"]))
            eff_est.append(abs(r["sum_estimate"] - r["v_all"]) / abs(r["v_all"]))
    return {"n_players": n_pl, "players_with_nonzero_value": nontrivial,
            "exact_inside_ci95": inside / n_pl if n_pl else None,
            "mean_l1_error_over_v": float(np.mean(rel_err)) if rel_err else None,
            "efficiency_exact_max_rel_err": max(eff_ex) if eff_ex else None,
            "efficiency_estimate_max_rel_err": max(eff_est) if eff_est else None}


def aggregate(res: dict[int, dict]) -> dict:
    ok = ok_results(res)
    real = _compare(list(ok.values()))
    stress = _compare([r["stress"] for r in ok.values()])
    differ = float(np.mean([r["top_by_criticality"] != r["top_by_shapley"] for r in ok.values()])) if ok else None
    ce = counterexample()
    # a 95% CI should contain the exact value for ~95% of players; "within CI" is read as >= 90% overall
    covs = [c["exact_inside_ci95"] for c in (real, stress) if c["exact_inside_ci95"] is not None]
    effs = [c["efficiency_estimate_max_rel_err"] for c in (real, stress)
            if c["efficiency_estimate_max_rel_err"] is not None]
    return {"n_seeds": len(ok), "failed_seeds": sorted(set(res) - set(ok)), "real_projects": real,
            "stress_networks": stress, "top_item_differs_criticality_vs_shapley": differ, "counterexample": ce,
            "pass": bool(covs and min(covs) >= 0.9 and effs and max(effs) <= 0.01)}


def plots(s: dict, res: dict[int, dict]) -> list[str]:
    plt = plt_style()
    d = out_dir(NAME)
    ok = ok_results(res)
    fig, ax = plt.subplots(figsize=(4.6, 4.2))
    cases = [r["stress"] for r in ok.values()]                 # the real projects are near-trivial (see table)
    ex = np.concatenate([np.array(r["exact"]) for r in cases]) / 1e3
    es = np.concatenate([np.array(r["estimate"]) for r in cases]) / 1e3
    ci = np.concatenate([np.array(r["ci95"]) for r in cases]) / 1e3
    ax.errorbar(ex, es, yerr=[es - ci[:, 0], ci[:, 1] - es], fmt="o", ms=4, color="#257de0", ecolor="#84b9f3",
                elinewidth=1, mec="white", mew=0.5)
    lim = [min(ex.min(), es.min()) - 0.1, max(ex.max(), es.max()) * 1.05 + 0.1]
    ax.plot(lim, lim, color="#191919", linewidth=1)
    ax.set_xlabel("Exact Shapley ($k, all 2ⁿ coalitions)")
    ax.set_ylabel("Estimator ± 95% CI ($k)")
    ax.set_title(f"Estimator vs exact, stress networks ({s['stress_networks']['n_players']} players)")
    fig.savefig(d / "exact_vs_estimate.png")
    plt.close(fig)

    ce = s["counterexample"]
    fig, axes = plt.subplots(1, 2, figsize=(6.4, 3.1), layout="constrained")
    axes[0].bar(["A", "B"], [ce["criticality"]["A"] * 100, ce["criticality"]["B"] * 100], color="#257de0", width=0.5)
    axes[0].set_title("On the critical path (%)")
    axes[1].bar(["A", "B"], [ce["shapley"]["A"] / 1e6, ce["shapley"]["B"] / 1e6], color="#dc3c3d", width=0.5)
    axes[1].set_title("Share of expected delay cost ($M)")
    for ax in axes:
        ax.grid(axis="x", visible=False)
    fig.suptitle("Criticality is not cost", fontsize=11, fontweight="semibold")
    fig.savefig(d / "criticality_vs_shapley.png")
    plt.close(fig)
    return ["exact_vs_estimate.png", "criticality_vs_shapley.png"]


def _fmt(v, kind: str) -> str:
    if v is None:
        return "-"
    return {"int": f"{v:,}", "pct": f"{v:.1%}", "pct2": f"{v:.2%}", "sci": f"{v:.1e}"}[kind]


def run(seeds: str = "10000-10019", workers: int | None = None, force: bool = False) -> dict:
    res = run_seeds(NAME, per_seed, parse_seeds(seeds), workers, force)
    s = aggregate(res)
    files = plots(s, res) if ok_results(res) else []
    ce = s["counterexample"]
    md = [f"# E4 Attribution sanity ({s['n_seeds']} held-out worlds, up to {N_PLAYERS} players each)", "",
          f"**Pass bar** (exact inside the estimator's 95% CI; Σφ within 1% of v(N)): **{verdict(s['pass'])}**", "",
          md_table(["Metric", "Real projects", "Stress networks"], [
              [k, _fmt(s["real_projects"][key], kind), _fmt(s["stress_networks"][key], kind)]
              for k, key, kind in (
                  ("Players compared", "n_players", "int"),
                  ("Players with non-zero value", "players_with_nonzero_value", "int"),
                  ("Exact value inside the estimator's 95% CI", "exact_inside_ci95", "pct"),
                  ("Mean Σ abs(estimate − exact) / v(N)", "mean_l1_error_over_v", "pct2"),
                  ("Efficiency, estimator: max abs(Σφ − v(N)) / v(N)", "efficiency_estimate_max_rel_err", "sci"),
                  ("Efficiency, exact: max abs(Σφ − v(N)) / v(N)", "efficiency_exact_max_rel_err", "sci"))]), "",
          f"Projects where the top item by criticality differs from the top item by Shapley cost: "
          f"{s['top_item_differs_criticality_vs_shapley']:.0%}. In the generated projects the cost usually sits in one "
          "or two items, so most players there carry zero value; the stress networks (8 interacting items, target at "
          "the median finish) are the hard test of the estimator.", "",
          f"**Counterexample.** {ce['story']} Criticality A {ce['criticality']['A']:.0%} vs B "
          f"{ce['criticality']['B']:.0%}; Shapley cost A {money(ce['shapley']['A'])} vs B {money(ce['shapley']['B'])}.",
          "", "Figures: " + ", ".join(files),
          "", "Note: the default seed range for E4 is 10000–10019 (exact enumeration runs 2⁸ coalitions per world)."]
    write_report(NAME, s, "\n".join(md))
    return s
