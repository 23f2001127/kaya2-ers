"""E7 Performance and cost: how fast and how cheap? (MD §10)

Runs sequentially (one process, so timings are not distorted by parallel work), on a few held-out worlds:
* the full pipeline (fast and full profiles) with every tool call timed through the audit log;
* the simulator alone with and without Shapley attribution (to report the pipeline excluding Shapley);
* repeated single-tool calls (score_vendor, forecast_lead_time, what_if, extract_promises per document) for
  p50/p95 latency.
LLM cost: S1 runs on free local backends (rules here; Ollama when running), so tokens and dollars are 0; the paid
Claude backend is opt-in only and is not used.

Pass bar: pipeline excluding Shapley < 10 s; cost reported.
"""

from __future__ import annotations

import time
from collections import defaultdict

import numpy as np

from ers.eval.common import md_table, ok_results, parse_seeds, run_seeds, verdict, world, write_report

NAME = "e7"


def per_seed(seed: int) -> dict:
    from ers.audit.log import add_sink, clear_sinks
    from ers.common.io import read_jsonl
    from ers.pipeline import project as PRJ
    from ers.pipeline import run as RUN
    from ers.pipeline import state as ST
    from ers.schema import Document
    from ers.specialists.extractor import service as S1
    from ers.specialists.extractor.local import RuleLLM
    from ers.specialists.extractor.registry import Registry
    from ers.specialists.forecaster import service as S2
    from ers.specialists.forecaster.fit import fit_history as fit_fc
    from ers.specialists.reliability import service as S3
    from ers.specialists.reliability.model import fit_history as fit_rel
    from ers.specialists.simulator import service as S4
    from ers.state.repo import Repo
    w = world(seed)
    rows: list[dict] = []
    clear_sinks()
    add_sink(rows.append)
    out: dict = {"seed": seed}
    t = time.perf_counter()
    fm, rm = fit_fc(w, persist=False), fit_rel(w)
    out["fit_seconds"] = time.perf_counter() - t                 # first fit of S2 + S3 on this world's history
    for profile in ("fast", "full"):
        repo = Repo(":memory:")
        pid = ST.init_project(w, repo)
        cfg = PRJ.config(profile)
        t = time.perf_counter()
        env = RUN.run_pipeline(pid, repo=repo, config=cfg, llm=RuleLLM())
        total = time.perf_counter() - t
        inp = RUN.project_inputs(repo, pid, cfg)
        st = inp.state
        sims = {}
        for shap in (True, False):
            t = time.perf_counter()
            S4.simulate_energization(st.project, inp.beliefs, st.activities, {**inp.sim, "shapley": shap},
                                     items=st.items, committed=st.committed)
            sims[shap] = time.perf_counter() - t
        t = time.perf_counter()
        again = RUN.run_pipeline(pid, repo=repo, config=cfg, llm=RuleLLM())
        cached = time.perf_counter() - t
        out[profile] = {"pipeline_seconds": total, "sim_with_shapley": sims[True], "sim_without_shapley": sims[False],
                        "pipeline_excl_shapley": total - sims[True] + sims[False], "cached_rerun_seconds": cached,
                        "n_scenarios": cfg.n_scenarios, "same_run": again.result.run_id == env.result.run_id,
                        "n_documents": len(st.documents), "n_items": len(st.items)}
    # repeated single-tool calls
    for it in st.items[:25]:
        S2.forecast_lead_time(it, st.project.as_of, fm)
    for v in st.vendors:
        S3.score_vendor(v.vendor_id, rm)
    top = [r.item_id for r in env.result.risk.item_risk[:5]]
    for i in top:
        S4.what_if(st.project, inp.beliefs, st.activities, {i: 14}, {**inp.sim, "shapley": False}, items=st.items)
    docs = [Document.model_validate(d) for d in read_jsonl(w / "documents" / "documents.jsonl")][:20]
    reg = Registry(st.items, st.vendors)
    tok_in = tok_out = 0
    for d in docs:
        e = S1.extract_promises([d], reg, [], llm=RuleLLM())
        if e.llm_usage:
            tok_in += e.llm_usage.input_tokens
            tok_out += e.llm_usage.output_tokens
    clear_sinks()
    timings = defaultdict(list)
    for r in rows:
        if r.get("timing_ms") is not None:
            timings[f"{r['specialist']}.{r['tool']}"].append(r["timing_ms"])
    out["tool_timings_ms"] = dict(timings)
    out["tokens"] = {"input": tok_in, "output": tok_out, "backend": "rules-v1"}
    return out


def aggregate(res: dict[int, dict]) -> dict:
    ok = ok_results(res)
    timings = defaultdict(list)
    for r in ok.values():
        for k, v in r["tool_timings_ms"].items():
            timings[k] += v
    tools = {k: {"n": len(v), "p50_ms": float(np.percentile(v, 50)), "p95_ms": float(np.percentile(v, 95))}
             for k, v in sorted(timings.items())}
    prof = {}
    for p in ("fast", "full"):
        rows = [r[p] for r in ok.values()]
        prof[p] = {k: float(np.mean([x[k] for x in rows])) for k in
                   ("pipeline_seconds", "pipeline_excl_shapley", "sim_with_shapley", "sim_without_shapley",
                    "cached_rerun_seconds", "n_scenarios")}
        prof[p]["max_pipeline_excl_shapley"] = float(max(x["pipeline_excl_shapley"] for x in rows))
    tok = sum(r["tokens"]["input"] + r["tokens"]["output"] for r in ok.values())
    return {"n_seeds": len(ok), "failed_seeds": sorted(set(res) - set(ok)), "profiles": prof, "tools": tools,
            "fit_seconds": float(np.mean([r["fit_seconds"] for r in ok.values()])), "llm_tokens": tok,
            "llm_cost_usd": 0.0, "pass": prof["full"]["max_pipeline_excl_shapley"] < 10.0}


def run(seeds: str = "10000-10002", workers: int | None = None, force: bool = False) -> dict:
    res = run_seeds(NAME, per_seed, parse_seeds(seeds), 1, force)
    s = aggregate(res)
    p = s["profiles"]
    md = [f"# E7 Performance and cost ({s['n_seeds']} worlds, one process, this machine)", "",
          f"**Pass bar** (full-profile pipeline excluding Shapley < 10 s): **{verdict(s['pass'])}**", "",
          md_table(["", "Fast profile", "Full profile"], [
              ["Scenarios", f"{p['fast']['n_scenarios']:,.0f}", f"{p['full']['n_scenarios']:,.0f}"],
              ["Pipeline, end to end (s)", f"{p['fast']['pipeline_seconds']:.1f}", f"{p['full']['pipeline_seconds']:.1f}"],
              ["Pipeline excluding Shapley (s)", f"{p['fast']['pipeline_excl_shapley']:.1f}",
               f"{p['full']['pipeline_excl_shapley']:.1f} (max {p['full']['max_pipeline_excl_shapley']:.1f})"],
              ["Simulator with Shapley (s)", f"{p['fast']['sim_with_shapley']:.1f}", f"{p['full']['sim_with_shapley']:.1f}"],
              ["Simulator without Shapley (s)", f"{p['fast']['sim_without_shapley']:.2f}",
               f"{p['full']['sim_without_shapley']:.2f}"],
              ["Re-run with unchanged inputs (s)", f"{p['fast']['cached_rerun_seconds']:.2f}",
               f"{p['full']['cached_rerun_seconds']:.2f}"]]), "",
          f"First fit of S2 + S3 on a world's history: {s['fit_seconds']:.1f} s (cached afterwards).", "",
          "Per-tool latency:", "",
          md_table(["Tool", "Calls", "p50 (ms)", "p95 (ms)"],
                   [[k, v["n"], f"{v['p50_ms']:.0f}", f"{v['p95_ms']:.0f}"] for k, v in s["tools"].items()]), "",
          f"**Cost.** LLM tokens used: {s['llm_tokens']:,}; cost $0.00 per document and per run. S1 runs on free "
          "local backends (rule extractor here; a local Ollama model when running); the paid Claude backend is "
          "opt-in only and was not used."]
    write_report(NAME, s, "\n".join(md))
    return s
