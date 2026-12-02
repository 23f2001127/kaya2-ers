"""E3 Decision quality: do ERS's recommended actions save money on the TRUE future? (MD §10)

Per held-out world, every policy picks actions from the same catalog under the same budget at `as_of`; each plan
is then scored on the realised future (true durations, true action outcomes): delay cost + spend + rental.
Policies: B0 do nothing, B1 tracker (latest promise vs need date), B2 highest criticality index, ERS greedy,
ERS MILP, ERS chosen (what the product recommends), and hindsight (best ≤ 3 actions knowing the future).

Pass bar: ERS beats B0–B2 on mean and P90 realized cost.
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

NAME = "e3"
POLICIES = ["B0 do nothing", "B1 tracker", "B2 criticality", "B3 spend budget", "ERS greedy", "ERS MILP", "ERS chosen",
            "Hindsight"]
BASELINES = ("B0 do nothing", "B1 tracker", "B2 criticality")


def per_seed(seed: int) -> dict:
    from ers.eval import policies as P
    from ers.eval.base import ers_run
    from ers.eval.truth import TrueWorld
    w = world(seed)
    tw = TrueWorld(w)
    run = ers_run(w, "fast", chases=False)
    st = run.inputs.state
    budget = st.project.recovery_budget
    sol = P.ers_solutions(run)
    plans = {"B0 do nothing": [], "B1 tracker": P.first_actionable(P.tracker_order(run), st.catalog, budget),
             "B2 criticality": P.first_actionable(P.criticality_order(run), st.catalog, budget),
             "B3 spend budget": P.fill(P.tracker_order(run), st.catalog, budget),
             "ERS greedy": sol["greedy"], "ERS MILP": sol["milp"], "ERS chosen": sol["chosen"]}
    out = {k: tw.outcome(v).to_dict() for k, v in plans.items()}
    hs, _ = P.hindsight(tw, budget)
    out["Hindsight"] = tw.outcome(hs).to_dict()
    return {"seed": seed, "budget": budget, "delay_cost_per_day": st.project.delay_cost_per_day, "policies": out,
            "ers_expected": {"p_on_time_before": run.result.plan.p_on_time_before,
                             "p_on_time_after": run.result.plan.p_on_time_after,
                             "expected_cost_before": run.result.plan.expected_cost_before,
                             "expected_cost_after": run.result.plan.expected_cost_after} if run.result.plan else None}


def aggregate(res: dict[int, dict]) -> dict:
    ok = ok_results(res)
    tot = {p: np.array([r["policies"][p]["total"] for r in ok.values()]) for p in POLICIES}
    stats = {}
    b0 = tot["B0 do nothing"]
    for p in POLICIES:
        v = tot[p]
        sav = b0 - v
        stats[p] = {"mean": float(v.mean()), "median": float(np.median(v)), "p90": float(np.quantile(v, 0.9)),
                    "mean_saving_vs_B0": float(sav.mean()),
                    "saving_ci95": [float(sav.mean() - 1.96 * sav.std(ddof=1) / np.sqrt(len(sav))),
                                    float(sav.mean() + 1.96 * sav.std(ddof=1) / np.sqrt(len(sav)))]
                    if len(sav) > 1 else None,
                    "share_worse_than_B0": float(np.mean(v > b0 + 1e-6)),
                    "mean_spend": float(np.mean([r["policies"][p]["spend"] + r["policies"][p]["rental"]
                                                 for r in ok.values()])),
                    "acted_share": float(np.mean([bool(r["policies"][p]["actions"]) for r in ok.values()]))}
    ers = stats["ERS chosen"]
    beats = all(ers["mean"] < stats[b]["mean"] and ers["p90"] < stats[b]["p90"] for b in BASELINES)
    beats_weak = all(ers["mean"] <= stats[b]["mean"] and ers["p90"] <= stats[b]["p90"] for b in BASELINES)
    beats_b3 = ers["mean"] < stats["B3 spend budget"]["mean"] and ers["p90"] < stats["B3 spend budget"]["p90"]
    hs = stats["Hindsight"]["mean_saving_vs_B0"]
    return {"n_seeds": len(ok), "failed_seeds": sorted(set(res) - set(ok)), "stats": stats,
            "captured_share_of_hindsight_saving": (ers["mean_saving_vs_B0"] / hs) if hs > 0 else None,
            "pass": beats, "pass_non_strict": beats_weak, "beats_B3": beats_b3,
            "_totals": {p: v.tolist() for p, v in tot.items()}}


def plots(s: dict) -> list[str]:
    plt = plt_style()
    d = out_dir(NAME)
    st = s["stats"]
    fig, ax = plt.subplots(figsize=(7.2, 3.8))
    x = np.arange(len(POLICIES))
    w = 0.38
    colors = ["#c2c2c2"] * 4 + ["#84b9f3", "#338ced", "#257de0", "#00b894"]
    ax.bar(x - w / 2, [st[p]["mean"] / 1e6 for p in POLICIES], w, color=colors, label="Mean")
    ax.bar(x + w / 2, [st[p]["p90"] / 1e6 for p in POLICIES], w, color=colors, alpha=0.55, hatch="//",
           edgecolor="white", label="P90")
    ax.set_xticks(x, [p.replace(" ", "\n", 1) for p in POLICIES], fontsize=8)
    ax.set_ylabel("Realized cost on the true future ($M)")
    ax.set_title(f"Decision quality over {s['n_seeds']} held-out projects (same budget)")
    from matplotlib.patches import Patch
    ax.legend(handles=[Patch(color="#8a8a8a", label="Mean"),
                       Patch(facecolor="#8a8a8a", alpha=0.55, hatch="//", edgecolor="white", label="P90")],
              loc="upper right", fontsize=8)
    fig.savefig(d / "realized_cost.png")
    plt.close(fig)
    return ["realized_cost.png"]


def run(seeds: str = DEFAULT_SEEDS, workers: int | None = None, force: bool = False) -> dict:
    res = run_seeds(NAME, per_seed, parse_seeds(seeds), workers, force)
    s = aggregate(res)
    files = plots(s)
    st = s["stats"]
    rows = [[p, money(st[p]["mean"]), money(st[p]["median"]), money(st[p]["p90"]), money(st[p]["mean_saving_vs_B0"]),
             (f"{money(st[p]['saving_ci95'][0])} to {money(st[p]['saving_ci95'][1])}" if st[p]["saving_ci95"] else "—"),
             f"{st[p]['share_worse_than_B0']:.0%}", f"{st[p]['acted_share']:.0%}"] for p in POLICIES]
    cap = s["captured_share_of_hindsight_saving"]
    md = [f"# E3 Decision quality ({s['n_seeds']} held-out worlds)", "",
          f"**Pass bar** (ERS chosen beats B0–B2 on mean and P90 realized cost): **{verdict(s['pass'])}**"
          + ("" if s["pass"] or not s["pass_non_strict"] else " (ties on P90: met non-strictly)"), "",
          md_table(["Policy", "Mean", "Median", "P90", "Mean saving vs B0", "95% CI", "Worse than B0", "Acts"], rows),
          "", "Realized cost = delay cost per day × days late + action spend + rental, on the true future. "
          "B3 (spend the whole budget in tracker order) is an extra baseline beyond the pass bar; "
          f"ERS {'beats' if s['beats_B3'] else 'does not beat'} it on both mean and P90.",
          f"ERS captured {cap:.0%} of the hindsight saving." if cap is not None else "", "",
          "Figures: " + ", ".join(files)]
    write_report(NAME, {k: v for k, v in s.items() if k != "_totals"}, "\n".join(md))
    return s
