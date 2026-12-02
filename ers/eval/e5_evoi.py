"""E5 Value of information: do we call the right vendors? (MD §10)

With a budget of k calls at `as_of`, each policy picks which items to ask about; an answer is honest (the item's
true remaining stage durations). ERS then re-plans with those answers (same catalog, budget, seed) and the plan is
scored on the true future. Policies: no calls, ERS EVOI ranking, "call the latest items" (highest P(late vs need
date)), random (mean of 3 draws), and perfect information on every item (upper bound).

Pass bar: ERS EVOI has the lowest realized cost among EVOI / call-all-late / random.
"""

from __future__ import annotations

import numpy as np

from ers.eval.common import (
    DEFAULT_SEEDS,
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

NAME = "e5"
K = 3
POLICIES = ["No calls", "Random", "Call latest", "ERS EVOI", "Perfect information"]


def per_seed(seed: int, k: int = K) -> dict:
    from ers.common.rng import child_rng
    from ers.eval import policies as P
    from ers.eval.base import ers_run
    from ers.eval.truth import TrueWorld
    from ers.specialists.planner import service as S5
    w = world(seed)
    tw = TrueWorld(w)
    run = ers_run(w, "fast", chases=False)
    st, inp, cfg = run.inputs.state, run.inputs, run.cfg
    callable_items = set(P.open_items(tw))
    chases = S5.plan_chases(st.project, inp.beliefs, st.activities, st.catalog, max(k, 5), items=st.items,
                            reliability=inp.reliability, settings=inp.sim, seed=cfg.seed, forecaster=inp.forecaster,
                            planner_overrides=cfg.planner).result
    evoi = [c.item_id for c in sorted(chases, key=lambda c: -c.evoi) if c.item_id in callable_items][:k]
    late = [r.item_id for r in sorted(run.result.risk.item_risk, key=lambda r: (-r.p_late_vs_roj, -r.shapley_cost))
            if r.item_id in callable_items][:k]
    rng = child_rng(seed, "e5-random")
    pool = sorted(callable_items)
    randoms = [sorted(rng.choice(pool, size=min(k, len(pool)), replace=False).tolist()) for _ in range(3)] \
        if pool else [[]]

    def plan_with(items: list[str]) -> dict:
        b = P.answered_beliefs(run, tw, items) if items else inp.beliefs
        plan = S5.recommend_recovery(st.project, b, st.activities, st.catalog, items=st.items, settings=inp.sim,
                                     seed=cfg.seed, forecaster=inp.forecaster, reliability=inp.reliability,
                                     planner_overrides=cfg.planner).result
        o = tw.outcome([c.action_id for c in plan.chosen]).to_dict()
        o["called"] = items
        return o

    out = {"No calls": plan_with([]), "ERS EVOI": plan_with(evoi), "Call latest": plan_with(late)}
    rs = [plan_with(r) for r in randoms]
    out["Random"] = {"total": float(np.mean([r["total"] for r in rs])), "draws": rs}
    out["Perfect information"] = plan_with(pool)
    return {"seed": seed, "k": k, "policies": out,
            "evoi_values": {c.item_id: c.evoi for c in chases}, "n_callable": len(pool)}


def aggregate(res: dict[int, dict]) -> dict:
    ok = ok_results(res)
    tot = {p: np.array([r["policies"][p]["total"] for r in ok.values()]) for p in POLICIES}
    base = tot["No calls"]
    stats = {p: {"mean": float(v.mean()), "median": float(np.median(v)), "p90": float(np.quantile(v, 0.9)),
                 "mean_saving_vs_no_calls": float((base - v).mean())} for p, v in tot.items()}
    for p in ("Random", "Call latest"):
        d = tot[p] - tot["ERS EVOI"]
        stats[p]["paired_gap_vs_evoi"] = float(d.mean())
        stats[p]["gap_ci95"] = [float(d.mean() - 1.96 * d.std(ddof=1) / np.sqrt(len(d))),
                                float(d.mean() + 1.96 * d.std(ddof=1) / np.sqrt(len(d)))] if len(d) > 1 else None
    ers = stats["ERS EVOI"]["mean"]
    passed = ers <= stats["Random"]["mean"] and ers <= stats["Call latest"]["mean"]
    strictly = ers < stats["Random"]["mean"] and ers < stats["Call latest"]["mean"]
    return {"n_seeds": len(ok), "failed_seeds": sorted(set(res) - set(ok)), "k": K, "stats": stats,
            "pass": passed, "strict": strictly,
            "plans_changed_by_evoi_answers": float(np.mean([r["policies"]["ERS EVOI"]["actions"]
                                                            != r["policies"]["No calls"]["actions"]
                                                            for r in ok.values()])) if ok else None}


def plots(s: dict) -> list[str]:
    plt = plt_style()
    d = out_dir(NAME)
    st = s["stats"]
    fig, ax = plt.subplots(figsize=(6.4, 3.6))
    vals = [st[p]["mean"] / 1e6 for p in POLICIES]
    colors = ["#c2c2c2", "#c2c2c2", "#c2c2c2", "#257de0", "#00b894"]
    ax.bar(POLICIES, vals, color=colors, width=0.6)
    for i, v in enumerate(vals):
        ax.text(i, v, f"${v:.1f}M", ha="center", va="bottom", fontsize=8, color="#191919")
    ax.set_ylabel("Mean realized cost ($M)")
    ax.set_title(f"Who to call: {s['k']} calls, then re-plan ({s['n_seeds']} projects)")
    ax.tick_params(axis="x", labelsize=8)
    fig.savefig(d / "evoi_policies.png")
    plt.close(fig)
    return ["evoi_policies.png"]


def run(seeds: str = DEFAULT_SEEDS, workers: int | None = None, force: bool = False) -> dict:
    res = run_seeds(NAME, per_seed, parse_seeds(seeds), workers, force)
    s = aggregate(res)
    files = plots(s)
    st = s["stats"]
    rows = [[p, money(st[p]["mean"]), money(st[p]["median"]), money(st[p]["p90"]),
             money(st[p]["mean_saving_vs_no_calls"]),
             (f"{money(st[p]['paired_gap_vs_evoi'])} ({money(st[p]['gap_ci95'][0])} to {money(st[p]['gap_ci95'][1])})"
              if st[p].get("gap_ci95") else "—")] for p in POLICIES]
    md = [f"# E5 Value of information ({s['n_seeds']} held-out worlds, {s['k']} calls)", "",
          f"**Pass bar** (ERS EVOI lowest realized cost vs call-latest and random): **{verdict(s['pass'])}**"
          + ("" if s["strict"] or not s["pass"] else " (tie)"), "",
          md_table(["Policy", "Mean", "Median", "P90", "Saving vs no calls", "Extra cost vs EVOI (95% CI)"], rows), "",
          f"Answers from the EVOI calls changed the recommended plan in {s['plans_changed_by_evoi_answers']:.0%} of "
          "projects. Answers are honest (true remaining durations); real answers are noisier, so this is the value "
          "of the *right question*, not of a perfect vendor.", "",
          "Figures: " + ", ".join(files)]
    write_report(NAME, s, "\n".join(md))
    return s
