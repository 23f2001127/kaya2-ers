"""E2 Bias recovery: does S3 learn each vendor's true schedule bias? (MD §10)

Per held-out world, S3 is fitted on the world's visible history only; we compare each vendor's posterior mean bias
with the generator's true `b_v`, the S3 label with the label implied by the true bias (|b| ≤ tol → RELIABLE,
b > tol → OPTIMISTIC, b < −tol → PADDED; tol = 0.05 as in S3), error against the number of observations, and the
misspecified vendors (late-revealing: they hold dates and reveal slips late, which the model does not assume).

Pass bar: r ≥ 0.8 for vendors with ≥ 8 observations; label accuracy ≥ 85%.
Label accuracy is reported two ways: strict (UNCERTAIN counts as wrong) and on decisive labels only.
"""

from __future__ import annotations

import numpy as np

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

NAME = "e2"
MIN_OBS = 8


def true_label(b: float, tol: float) -> str:
    return "OPTIMISTIC" if b > tol else ("PADDED" if b < -tol else "RELIABLE")


def per_seed(seed: int) -> dict:
    from ers.common.config import get_settings
    from ers.specialists.reliability import service as S3
    from ers.specialists.reliability.model import fit_history
    w = world(seed)
    t = truth(w)
    rm = fit_history(w)
    tol = get_settings().reliability.tol
    rows = []
    for tv in t.vendors:
        r = S3.score_vendor(tv["vendor_id"], rm).result
        rows.append({"vendor_id": tv["vendor_id"], "true_bias": tv["bias"], "archetype": tv["archetype"],
                     "late_revealing": tv["late_revealing"], "post_mean": r.bias_mean, "ci90": list(r.bias_ci90),
                     "n_obs": r.n_obs, "n_eff": r.n_eff, "label": r.label, "true_label": true_label(tv["bias"], tol)})
    return {"seed": seed, "vendors": rows}


def aggregate(res: dict[int, dict]) -> dict:
    ok = ok_results(res)
    v = [r for x in ok.values() for r in x["vendors"]]
    enough = [r for r in v if r["n_obs"] >= MIN_OBS]

    def corr(rows):
        if len(rows) < 3:
            return None
        return float(np.corrcoef([r["true_bias"] for r in rows], [r["post_mean"] for r in rows])[0, 1])

    def acc(rows, decisive_only=False):
        rows = [r for r in rows if r["label"] != "INSUFFICIENT_DATA"]
        if decisive_only:
            rows = [r for r in rows if r["label"] != "UNCERTAIN"]
        return (float(np.mean([r["label"] == r["true_label"] for r in rows])) if rows else None), len(rows)

    def cover(rows):
        return float(np.mean([r["ci90"][0] <= r["true_bias"] <= r["ci90"][1] for r in rows])) if rows else None

    labels = ["OPTIMISTIC", "RELIABLE", "PADDED"]
    pred = labels + ["UNCERTAIN", "INSUFFICIENT_DATA"]
    conf = {tl: {pl: sum(1 for r in v if r["true_label"] == tl and r["label"] == pl) for pl in pred} for tl in labels}
    bins = [(0, 3), (3, 8), (8, 20), (20, 60), (60, 10**9)]
    curve = []
    for lo, hi in bins:
        rows = [r for r in v if lo <= r["n_obs"] < hi]
        if rows:
            curve.append({"n_obs": f"{lo}–{hi - 1 if hi < 10**9 else '∞'}", "n": len(rows),
                          "mae": float(np.mean([abs(r["post_mean"] - r["true_bias"]) for r in rows]))})
    late, not_late = [r for r in enough if r["late_revealing"]], [r for r in enough if not r["late_revealing"]]
    a_strict, n_strict = acc(enough)
    a_dec, n_dec = acc(enough, True)
    r_all = corr(enough)
    archetypes = {}
    for a in sorted({r["archetype"] for r in v}):
        rows = [r for r in enough if r["archetype"] == a]
        archetypes[a] = {"n": len(rows), "accuracy_strict": acc(rows)[0],
                         "mae": float(np.mean([abs(r["post_mean"] - r["true_bias"]) for r in rows])) if rows else None}
    return {"n_seeds": len(ok), "failed_seeds": sorted(set(res) - set(ok)), "n_vendors": len(v),
            "n_vendors_min_obs": len(enough), "min_obs": MIN_OBS,
            "r": r_all, "r_all_vendors": corr(v), "ci90_coverage": cover(enough),
            "label_accuracy_strict": a_strict, "n_label_strict": n_strict,
            "label_accuracy_decisive": a_dec, "n_label_decisive": n_dec,
            "uncertain_share": float(np.mean([r["label"] == "UNCERTAIN" for r in enough])) if enough else None,
            "confusion": conf, "error_vs_obs": curve, "archetypes": archetypes,
            "late_revealing": {"n": len(late), "r": corr(late), "accuracy_strict": acc(late)[0],
                               "mae": float(np.mean([abs(r["post_mean"] - r["true_bias"]) for r in late]))
                               if late else None},
            "not_late_revealing": {"n": len(not_late), "r": corr(not_late), "accuracy_strict": acc(not_late)[0]},
            "pass": (r_all is not None and r_all >= 0.8 and a_strict is not None and a_strict >= 0.85),
            "_points": [(r["true_bias"], r["post_mean"], r["n_obs"], r["late_revealing"]) for r in v]}


def plots(s: dict) -> list[str]:
    plt = plt_style()
    d = out_dir(NAME)
    pts = np.array([p[:3] for p in s["_points"]], dtype=float)
    late = np.array([p[3] for p in s["_points"]], dtype=bool)
    fig, ax = plt.subplots(figsize=(4.8, 4.4))
    m = pts[:, 2] >= MIN_OBS
    ax.scatter(pts[m & ~late, 0], pts[m & ~late, 1], s=14, alpha=0.75, label=f"≥ {MIN_OBS} obs", color="#257de0",
               edgecolor="white", linewidth=0.5)
    ax.scatter(pts[m & late, 0], pts[m & late, 1], s=16, alpha=0.85, label="≥ 8 obs, late-revealing", color="#f47230",
               edgecolor="white", linewidth=0.5)
    ax.scatter(pts[~m, 0], pts[~m, 1], s=12, alpha=0.5, label=f"< {MIN_OBS} obs", color="#c2c2c2")
    lim = [min(pts[:, 0].min(), pts[:, 1].min()) - 0.02, max(pts[:, 0].max(), pts[:, 1].max()) + 0.02]
    ax.plot(lim, lim, color="#191919", linewidth=1)
    ax.set_xlim(lim)
    ax.set_ylim(lim)
    ax.set_xlabel("True vendor bias b")
    ax.set_ylabel("S3 posterior mean")
    ax.set_title(f"Bias recovery (r = {s['r']:.3f}, ≥ {MIN_OBS} obs)")
    ax.legend(fontsize=8, loc="upper left")
    fig.savefig(d / "bias_scatter.png")
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(5.2, 3.2))
    c = s["error_vs_obs"]
    ax.bar([x["n_obs"] for x in c], [x["mae"] for x in c], color="#257de0", width=0.6)
    for i, x in enumerate(c):
        ax.text(i, x["mae"], f"n={x['n']}", ha="center", va="bottom", fontsize=8, color="#666666")
    ax.set_xlabel("Observations per vendor")
    ax.set_ylabel("Mean |posterior − truth|")
    ax.set_title("Error shrinks with data")
    fig.savefig(d / "error_vs_obs.png")
    plt.close(fig)
    return ["bias_scatter.png", "error_vs_obs.png"]


def run(seeds: str = DEFAULT_SEEDS, workers: int | None = None, force: bool = False) -> dict:
    res = run_seeds(NAME, per_seed, parse_seeds(seeds), workers, force)
    s = aggregate(res)
    files = plots(s) if s["_points"] else []
    conf = s["confusion"]
    pred = ["OPTIMISTIC", "RELIABLE", "PADDED", "UNCERTAIN", "INSUFFICIENT_DATA"]
    md = [f"# E2 Bias recovery ({s['n_seeds']} held-out worlds, {s['n_vendors']} vendors)", "",
          f"**Pass bar** (r ≥ 0.8 with ≥ {MIN_OBS} obs; strict label accuracy ≥ 85%): **{verdict(s['pass'])}**", "",
          md_table(["Metric", "Value"], [
              [f"Correlation, vendors with ≥ {MIN_OBS} obs (n = {s['n_vendors_min_obs']})", f"{s['r']:.3f}"],
              ["Correlation, all vendors", f"{s['r_all_vendors']:.3f}"],
              ["90% credible interval covers the truth", f"{s['ci90_coverage']:.1%}"],
              [f"Label accuracy, strict (UNCERTAIN = wrong, n = {s['n_label_strict']})",
               f"{s['label_accuracy_strict']:.1%}"],
              [f"Label accuracy, decisive labels only (n = {s['n_label_decisive']})",
               f"{s['label_accuracy_decisive']:.1%}"],
              ["Share labelled UNCERTAIN", f"{s['uncertain_share']:.1%}"],
              [f"Late-revealing vendors (misspecified, n = {s['late_revealing']['n']}): r / accuracy",
               f"{(s['late_revealing']['r'] or float('nan')):.3f} / "
               f"{(s['late_revealing']['accuracy_strict'] or float('nan')):.1%}"]]), "",
          "Confusion (rows: label implied by the true bias; columns: S3 label):", "",
          md_table(["True \\ S3"] + pred, [[tl] + [conf[tl][p] for p in pred] for tl in conf]), "",
          "Error against observations:", "",
          md_table(["Obs", "Vendors", "Mean abs error"], [[c["n_obs"], c["n"], f"{c['mae']:.3f}"]
                                                          for c in s["error_vs_obs"]]), "",
          "Figures: " + ", ".join(files)]
    write_report(NAME, {k: v for k, v in s.items() if k != "_points"}, "\n".join(md))
    return s
