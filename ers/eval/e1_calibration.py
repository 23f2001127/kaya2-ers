"""E1 Calibration: are our ranges honest? (MD §10)

Three levels, all on held-out worlds (S2/S3 fitted on each world's own history, tested on its live project):

A. Stage durations (S2): for every awarded live item and stage, the true duration against the forecast made from
   the item's features. Compared: (a) the vendor's promise taken as a point, (b) the uncalibrated model
   (normalized log residual assumed N(0,1)), (c) the conformal model (Mondrian knots). PIT histograms for (b), (c).
B. Item arrival (the belief ERS acts on): for every awarded item still to arrive, the true on-site date against
   the simulated arrival distribution at `as_of`: forecaster only vs ERS fused (S2 + S3-corrected promises).
C. Energization: share of projects energizing (truth, no action) by ERS's P50 / P80 date; Brier score of
   P(on time) against the generator's truth-model probability at as-of and the base rate.

Pass bar: A(c) within ±3 pp of nominal at 50/80/90%.
"""

from __future__ import annotations

from datetime import date

import numpy as np
from scipy import stats

from ers.eval.common import (
    DEFAULT_SEEDS,
    md_table,
    ok_results,
    out_dir,
    parse_seeds,
    plt_style,
    run_seeds,
    truth,
    verdict,
    world,
    write_report,
)

NAME = "e1"
LEVELS = (0.5, 0.8, 0.9)
KNOT_OF = {0.5: ("p25", "p75"), 0.8: ("p10", "p90"), 0.9: ("p05", "p95")}
KEYS = ("p05", "p10", "p25", "p50", "p75", "p80", "p90", "p95")
QL = np.array([0.05, 0.10, 0.25, 0.50, 0.75, 0.80, 0.90, 0.95])
DUR = ("SUBMITTAL_PREP", "SUBMITTAL_REVIEW", "FABRICATION", "FAT", "SHIPPING")


def _knot_pit(r: float, kn: dict) -> float:
    xs = np.array([kn[k] for k in KEYS])
    return float(np.interp(r, xs, QL, left=0.025, right=0.975))


def per_seed(seed: int) -> dict:
    from ers.eval.base import ers_run
    from ers.pipeline.beliefs import build_beliefs
    from ers.specialists.forecaster.service import feature_row
    from ers.specialists.simulator import service as S4

    w = world(seed)
    t = truth(w)
    run = ers_run(w, "fast", chases=False)
    st, inp = run.inputs.state, run.inputs
    fm = inp.forecaster
    as_of = st.project.as_of

    # A. stage durations
    stage_rows = []
    for it in st.items:
        ti = t.items[it.item_id]
        if not ti["awarded"] or it.category.value not in fm.categories:
            continue
        row = feature_row(fm, it, as_of)
        for s in DUR:
            m = fm.stages[s]
            y = float(ti["durations"][s])
            r = float((np.log(max(y, 0.5)) - m.mu([row])[0]) / m.sig([row])[0])
            kn, method = fm.knots_for(s, row.category)
            stage_rows.append({"item": it.item_id, "stage": s, "category": row.category, "r": r,
                               "in_conf": {str(lv): bool(kn[KNOT_OF[lv][0]] <= r <= kn[KNOT_OF[lv][1]])
                                           for lv in LEVELS},
                               "in_unc": {str(lv): bool(abs(r) <= stats.norm.ppf(0.5 + lv / 2)) for lv in LEVELS},
                               "pit_conf": _knot_pit(r, kn), "pit_unc": float(stats.norm.cdf(r)), "method": method})
    # (a) vendor promise as a point: live promises resolved in the truth
    promises = [{"exact": p["promised_date"] == p["actual_date"],
                 "late": p["actual_date"] > p["promised_date"]} for p in t.live_promises if p["kind"] == "PROMISE"]

    # B. item arrival
    sim = {**inp.sim, "shapley": False}
    fused_run, _ = S4.run_sim(st.project, inp.beliefs, st.activities, S4.SimSettings.from_any(sim), track=False)
    fc_beliefs, _ = build_beliefs(st.items, as_of, fm, inp.reliability, [], seed=run.cfg.seed)
    fc_run, _ = S4.run_sim(st.project, fc_beliefs, st.activities, S4.SimSettings.from_any(sim), track=False)
    latest = {}
    for e in sorted(st.events, key=lambda e: (e.stated_at, e.event_id)):
        if e.event_type == "PROMISE" and e.stage.value == "ON_SITE" and e.item_id and e.promised_date:
            latest[e.item_id] = e.promised_date
    arrivals = []
    for it in st.items:
        ti = t.items[it.item_id]
        if not ti["awarded"]:
            continue
        actual = date.fromisoformat(ti["actual"]["ON_SITE"])
        if actual <= as_of:
            continue
        off = (actual - as_of).days
        rec = {"item": it.item_id, "actual_offset": off}
        for name, rr in (("fused", fused_run), ("forecaster", fc_run)):
            col = rr.F[:, rr.graph.item_onsite[it.item_id]]
            pit = float(np.mean(np.ceil(col) <= off))
            qs = np.quantile(np.ceil(col), [0.05, 0.1, 0.25, 0.75, 0.9, 0.95])
            rec[name] = {"pit": pit, "in": {"0.5": bool(qs[2] <= off <= qs[3]), "0.8": bool(qs[1] <= off <= qs[4]),
                                            "0.9": bool(qs[0] <= off <= qs[5])}}
        if it.item_id in latest:
            rec["promise_exact"] = latest[it.item_id] == actual
            rec["promise_late"] = actual > latest[it.item_id]
        arrivals.append(rec)

    # C. energization
    te = date.fromisoformat(t.energization["actual_no_action"])
    q = run.result.risk.quantile_dates
    ener = {"actual": te.isoformat(), "p50": q["p50"].isoformat(), "p80": q["p80"].isoformat(),
            "within_p50": te <= q["p50"], "within_p80": te <= q["p80"], "p_on_time": run.result.risk.p_on_time,
            "on_time": te <= st.project.target_energization, "p_oracle": t.energization["p_target_baseline"],
            "n_scenarios": run.result.risk.n_scenarios}
    return {"seed": seed, "stage_rows": stage_rows, "promises": promises, "arrivals": arrivals, "energization": ener,
            "forecaster_test_coverage": fm.test_coverage}


def _cov(rows, key) -> dict[str, float]:
    return {str(lv): float(np.mean([r[key][str(lv)] for r in rows])) if rows else float("nan") for lv in LEVELS}


def _binom_ci(p: float, n: int) -> tuple[float, float]:
    se = np.sqrt(max(p * (1 - p), 1e-9) / max(n, 1))
    return p - 1.96 * se, p + 1.96 * se


def aggregate(res: dict[int, dict]) -> dict:
    ok = ok_results(res)
    stage = [r for x in ok.values() for r in x["stage_rows"]]
    arr = [r for x in ok.values() for r in x["arrivals"]]
    prom = [p for x in ok.values() for p in x["promises"]]
    en = [x["energization"] for x in ok.values()]
    cov_conf, cov_unc = _cov(stage, "in_conf"), _cov(stage, "in_unc")
    by_stage = {s: _cov([r for r in stage if r["stage"] == s], "in_conf") for s in DUR}
    fused = {str(lv): float(np.mean([a["fused"]["in"][str(lv)] for a in arr])) for lv in LEVELS} if arr else {}
    fc = {str(lv): float(np.mean([a["forecaster"]["in"][str(lv)] for a in arr])) for lv in LEVELS} if arr else {}
    p_exact = float(np.mean([p["exact"] for p in prom])) if prom else float("nan")
    p_late = float(np.mean([p["late"] for p in prom])) if prom else float("nan")
    arr_prom = [a for a in arr if "promise_exact" in a]
    y = np.array([e["on_time"] for e in en], dtype=float)
    p_ers = np.array([e["p_on_time"] for e in en])
    p_or = np.array([e["p_oracle"] for e in en])
    base = float(y.mean()) if y.size else float("nan")
    passed = all(abs(cov_conf[str(lv)] - lv) <= 0.03 for lv in LEVELS) if stage else None
    return {
        "n_seeds": len(ok), "failed_seeds": sorted(set(res) - set(ok)), "pass": passed,
        "A_stage": {"n": len(stage), "conformal": cov_conf, "uncalibrated": cov_unc, "conformal_by_stage": by_stage,
                    "promise_point": {"n": len(prom), "exactly_on_promised_date": p_exact,
                                      "later_than_promised": p_late},
                    "pass": passed},
        "B_arrival": {"n": len(arr), "ers_fused": fused, "forecaster_only": fc,
                      "latest_promise_point": {"n": len(arr_prom),
                                               "exact": float(np.mean([a["promise_exact"] for a in arr_prom]))
                                               if arr_prom else float("nan"),
                                               "late": float(np.mean([a["promise_late"] for a in arr_prom]))
                                               if arr_prom else float("nan")}},
        "C_energization": {"n": len(en), "within_p50": float(np.mean([e["within_p50"] for e in en])) if en else None,
                           "within_p80": float(np.mean([e["within_p80"] for e in en])) if en else None,
                           "within_p80_ci95": _binom_ci(float(np.mean([e["within_p80"] for e in en])), len(en))
                           if en else None,
                           "brier_ers": float(np.mean((p_ers - y) ** 2)) if en else None,
                           "brier_oracle": float(np.mean((p_or - y) ** 2)) if en else None,
                           "brier_base_rate": float(np.mean((base - y) ** 2)) if en else None,
                           "on_time_rate": base},
        "_pits": {"stage_conf": [r["pit_conf"] for r in stage], "stage_unc": [r["pit_unc"] for r in stage],
                  "arr_fused": [a["fused"]["pit"] for a in arr], "arr_fc": [a["forecaster"]["pit"] for a in arr]},
    }


def plots(summary: dict) -> list[str]:
    plt = plt_style()
    d = out_dir(NAME)
    files = []
    A = summary["A_stage"]
    fig, ax = plt.subplots(figsize=(6.4, 3.6))
    x = np.arange(len(LEVELS))
    w = 0.26
    ax.bar(x - w, [lv * 100 for lv in LEVELS], w, color="#c2c2c2", label="Nominal")
    ax.bar(x, [A["uncalibrated"][str(lv)] * 100 for lv in LEVELS], w, label="Uncalibrated (normal)")
    ax.bar(x + w, [A["conformal"][str(lv)] * 100 for lv in LEVELS], w, label="Conformal (ERS)")
    ax.set_xticks(x, [f"{int(lv * 100)}% interval" for lv in LEVELS])
    ax.set_ylabel("Share of true durations inside")
    ax.set_ylim(0, 100)
    ax.set_title(f"Stage-duration interval coverage (n = {A['n']:,})")
    ax.legend(loc="upper left", ncols=3, fontsize=8)
    fig.savefig(d / "coverage_stage.png")
    plt.close(fig)
    files.append("coverage_stage.png")

    fig, axes = plt.subplots(1, 2, figsize=(8, 3.2), sharey=True)
    for ax, key, title in ((axes[0], "stage_unc", "Uncalibrated"), (axes[1], "stage_conf", "Conformal (ERS)")):
        v = summary["_pits"][key]
        ax.hist(v, bins=10, range=(0, 1), color="#257de0", edgecolor="white", linewidth=2,
                weights=np.full(len(v), 10 / max(len(v), 1)))
        ax.axhline(1.0, color="#191919", linewidth=1)
        ax.set_title(f"PIT, {title}")
        ax.set_xlabel("PIT value")
    axes[0].set_ylabel("Density (flat = calibrated)")
    fig.savefig(d / "pit_stage.png")
    plt.close(fig)
    files.append("pit_stage.png")

    B = summary["B_arrival"]
    if B["n"]:
        fig, ax = plt.subplots(figsize=(6.4, 3.6))
        ax.bar(x - w, [lv * 100 for lv in LEVELS], w, color="#c2c2c2", label="Nominal")
        ax.bar(x, [B["forecaster_only"][str(lv)] * 100 for lv in LEVELS], w, label="Forecaster only")
        ax.bar(x + w, [B["ers_fused"][str(lv)] * 100 for lv in LEVELS], w, label="ERS fused (with promises)")
        ax.set_xticks(x, [f"{int(lv * 100)}% interval" for lv in LEVELS])
        ax.set_ylim(0, 100)
        ax.set_ylabel("Share of true arrivals inside")
        ax.set_title(f"Item arrival interval coverage at as-of (n = {B['n']:,})")
        ax.legend(loc="upper left", ncols=3, fontsize=8)
        fig.savefig(d / "coverage_arrival.png")
        plt.close(fig)
        files.append("coverage_arrival.png")
    return files


def run(seeds: str = DEFAULT_SEEDS, workers: int | None = None, force: bool = False) -> dict:
    res = run_seeds(NAME, per_seed, parse_seeds(seeds), workers, force)
    s = aggregate(res)
    files = plots(s)
    A, B, C = s["A_stage"], s["B_arrival"], s["C_energization"]
    rows = [[f"{int(lv * 100)}%", f"{A['uncalibrated'][str(lv)]:.1%}", f"{A['conformal'][str(lv)]:.1%}",
             f"{B['forecaster_only'].get(str(lv), float('nan')):.1%}", f"{B['ers_fused'].get(str(lv), float('nan')):.1%}"]
            for lv in LEVELS]
    md = [f"# E1 Calibration ({s['n_seeds']} held-out worlds)", "",
          f"**Pass bar** (stage durations, conformal within ±3 pp of nominal): **{verdict(A['pass'])}**", "",
          md_table(["Nominal", "Stage: uncalibrated", "Stage: conformal (ERS)", "Arrival: forecaster only",
                    "Arrival: ERS fused"], rows), "",
          f"Stage rows: {A['n']:,}; arrival rows: {B['n']:,}.", "",
          f"**Vendor promise as a point** (no range): the actual date equalled the promised date in "
          f"{A['promise_point']['exactly_on_promised_date']:.1%} of {A['promise_point']['n']:,} live promises and was "
          f"later in {A['promise_point']['later_than_promised']:.1%}.", "",
          f"**Energization** over {C['n']} projects (truth, no action): {C['within_p50']:.0%} by ERS's P50 date, "
          f"{C['within_p80']:.0%} by its P80 date (95% CI {C['within_p80_ci95'][0]:.0%}–{C['within_p80_ci95'][1]:.0%}). "
          f"Brier score of P(on time): ERS {C['brier_ers']:.3f}; the generator's own truth-model probability at as-of "
          f"(knows the true duration model, sees no vendor statements or planted shocks) {C['brier_oracle']:.3f}; "
          f"base rate {C['brier_base_rate']:.3f} (lower is better; 50 projects, so differences are noisy).", "",
          "Conformal coverage by stage:", "",
          md_table(["Stage", "50%", "80%", "90%"],
                   [[k] + [f"{v[str(lv)]:.1%}" for lv in LEVELS] for k, v in A["conformal_by_stage"].items()]), "",
          "Figures: " + ", ".join(files)]
    write_report(NAME, {k: v for k, v in s.items() if k != "_pits"}, "\n".join(md))
    return s
