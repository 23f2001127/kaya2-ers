"""`ers eval <name|all>` and the final report (T7.9): reports/final/{summary.md, summary.json, *.png}."""

from __future__ import annotations

import json
import shutil
import time
from collections.abc import Callable

from ers.eval.common import DEFAULT_SEEDS, REPORTS, money, verdict

EVALS: dict[str, tuple[str, str]] = {
    # name: (module, default seeds)
    "e1": ("ers.eval.e1_calibration", DEFAULT_SEEDS),
    "e2": ("ers.eval.e2_bias", DEFAULT_SEEDS),
    "e3": ("ers.eval.e3_decisions", DEFAULT_SEEDS),
    "e4": ("ers.eval.e4_shapley", "10000-10019"),
    "e5": ("ers.eval.e5_evoi", DEFAULT_SEEDS),
    "e6": ("ers.eval.e6_extraction", DEFAULT_SEEDS),
    "e7": ("ers.eval.e7_performance", "10000-10002"),
    "e8": ("ers.eval.e8_resilience", "10000-10004"),
}
FIGURES = {"e1": ["coverage_stage.png", "pit_stage.png", "coverage_arrival.png"],
           "e2": ["bias_scatter.png", "error_vs_obs.png"], "e3": ["realized_cost.png"],
           "e4": ["exact_vs_estimate.png", "criticality_vs_shapley.png"], "e5": ["evoi_policies.png"]}


def run_eval(name: str, seeds: str | None = None, workers: int | None = None, force: bool = False) -> dict:
    import importlib
    mod, default = EVALS[name]
    return importlib.import_module(mod).run(seeds or default, workers=workers, force=force)


def run_all(seeds: str | None = None, workers: int | None = None, force: bool = False,
            log: Callable[[str], None] = print) -> dict:
    """Runs every eval (each with its default seed range unless `seeds` is given) and writes reports/final/."""
    results = {}
    for name in EVALS:
        t = time.perf_counter()
        log(f"== {name}")
        results[name] = run_eval(name, seeds, workers, force)
        log(f"== {name} done in {time.perf_counter() - t:.0f} s: {verdict(results[name].get('pass'))}")
    write_final()
    return results


def _load(name: str) -> dict | None:
    p = REPORTS / name / "summary.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def headline(name: str, s: dict) -> str:
    """One line per eval for the README/deck, from the stored summary."""
    try:
        if name == "e1":
            a, c = s["A_stage"], s["C_energization"]
            return (f"Stage intervals (conformal) cover {a['conformal']['0.5']:.0%} / {a['conformal']['0.8']:.0%} / "
                    f"{a['conformal']['0.9']:.0%} at nominal 50/80/90 (uncalibrated "
                    f"{a['uncalibrated']['0.8']:.0%} at 80); vendor promises are hit exactly "
                    f"{a['promise_point']['exactly_on_promised_date']:.0%} of the time; {c['within_p80']:.0%} of "
                    f"projects energize by ERS's P80 date.")
        if name == "e2":
            return (f"Vendor bias recovered with r = {s['r']:.3f} (≥ {s['min_obs']} obs); labels "
                    f"{s['label_accuracy_strict']:.0%} correct (strict), {s['label_accuracy_decisive']:.0%} when "
                    f"decisive.")
        if name == "e3":
            st = s["stats"]
            e, b0 = st["ERS chosen"], st["B0 do nothing"]
            best_b = min(("B1 tracker", "B2 criticality"), key=lambda k: st[k]["mean"])
            return (f"On the true future ERS cuts mean realized cost from {money(b0['mean'])} (do nothing) and "
                    f"{money(st[best_b]['mean'])} (best heuristic) to {money(e['mean'])}; P90 {money(e['p90'])} vs "
                    f"{money(b0['p90'])}.")
        if name == "e4":
            return (f"Shapley estimator vs exact: {s['stress_networks']['exact_inside_ci95']:.0%} of exact values "
                    f"inside the 95% CI on stress networks, efficiency error "
                    f"{s['stress_networks']['efficiency_estimate_max_rel_err']:.0e}; top item by criticality ≠ top "
                    f"by cost in {s['top_item_differs_criticality_vs_shapley']:.0%} of projects.")
        if name == "e5":
            st = s["stats"]
            tie = abs(st["ERS EVOI"]["mean"] - st["Call latest"]["mean"]) < 1.0
            return (f"With {s['k']} calls, EVOI calls lead to {money(st['ERS EVOI']['mean'])} mean realized cost vs "
                    f"{money(st['Call latest']['mean'])} (call the latest{': a tie' if tie else ''}) and "
                    f"{money(st['Random']['mean'])} (random); no calls {money(st['No calls']['mean'])}.")
        if name == "e6":
            return (f"Extraction P {s['precision']:.2f} / R {s['recall']:.2f} / link {s['link_accuracy']:.2f}, "
                    f"unverified quotes {s['unverified_quote_rate']:.0%} (template text: an upper bound).")
        if name == "e7":
            p = s["profiles"]["full"]
            return (f"Full pipeline {p['pipeline_seconds']:.1f} s ({p['pipeline_excl_shapley']:.1f} s without "
                    f"Shapley), unchanged re-run {p['cached_rerun_seconds']:.2f} s; LLM cost $0.")
        if name == "e8":
            return (f"{s['identical']}/{s['n_seeds']} crash-and-restart replays end in the identical state; "
                    f"{s['duplicates']} duplicate actions.")
    except (KeyError, TypeError, ValueError) as exc:
        return f"(summary incomplete: {exc})"
    return ""


TITLES = {"e1": "Calibration", "e2": "Bias recovery", "e3": "Decision quality", "e4": "Attribution sanity",
          "e5": "Value of information", "e6": "Extraction", "e7": "Performance and cost", "e8": "Resilience"}


def write_final() -> str:
    final = REPORTS / "final"
    final.mkdir(parents=True, exist_ok=True)
    rows, summ = [], {}
    for name in EVALS:
        s = _load(name)
        if s is None:
            rows.append(f"| {name.upper()} {TITLES[name]} | not run | |")
            continue
        summ[name] = {"pass": s.get("pass"), "n_seeds": s.get("n_seeds"), "headline": headline(name, s)}
        rows.append(f"| {name.upper()} {TITLES[name]} | **{verdict(s.get('pass'))}** | {headline(name, s)} |")
        for f in FIGURES.get(name, []):
            src = REPORTS / name / f
            if src.exists():
                shutil.copy2(src, final / f"{name}_{f}")
    md = "\n".join(["# ERS evaluation results", "",
                    "Held-out synthetic worlds (seeds 10000+), hidden truth used only by the eval harness. "
                    "Per-eval details: `reports/eN/table.md`.", "",
                    "| Eval | Pass bar | Result |", "|---|---|---|", *rows, ""])
    (final / "summary.md").write_text(md, encoding="utf-8")
    (final / "summary.json").write_text(json.dumps(summ, indent=2), encoding="utf-8")
    return md
