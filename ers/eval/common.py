"""Shared evaluation harness (Phase 7, MD §10). The only package allowed to read `_truth/`.

* Held-out worlds are generated once per seed into `data/eval/worlds/proj_<seed>` (deterministic generator).
* Each eval computes one JSON result per seed in a process pool, cached in `reports/<eval>/seeds/<seed>.json`
  (re-runs resume; `force=True` recomputes), then aggregates into `summary.json`, `table.md` and PNG figures.
"""

from __future__ import annotations

import json
import os
import traceback
from collections.abc import Callable, Iterable
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np

from ers.common.config import ROOT
from ers.common.io import read_csv, read_json, read_jsonl

EVAL_WORLDS = ROOT / "data" / "eval" / "worlds"
REPORTS = ROOT / "reports"
DEFAULT_SEEDS = "10000-10049"


def parse_seeds(spec: str | Iterable[int]) -> list[int]:
    if not isinstance(spec, str):
        return sorted(set(int(s) for s in spec))
    out: set[int] = set()
    for part in spec.split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-")
            out.update(range(int(a), int(b) + 1))
        elif part:
            out.add(int(part))
    return sorted(out)


def world(seed: int) -> Path:
    """The held-out world for `seed`, generated on first use (generation is deterministic)."""
    from ers.generator.world import GENERATOR_VERSION, generate_world
    w = EVAL_WORLDS / f"proj_{seed}"
    man = w / "manifest.json"
    if man.exists():
        try:
            if json.loads(man.read_text(encoding="utf-8")).get("generator_version") == GENERATOR_VERSION:
                return w
        except (OSError, ValueError):
            pass
    EVAL_WORLDS.mkdir(parents=True, exist_ok=True)
    return generate_world(seed, EVAL_WORLDS)


@dataclass
class Truth:
    """Hidden truth of one world (eval only)."""

    vendors: list[dict]
    items: dict[str, dict]
    activities: dict[str, float]
    energization: dict
    catalog: dict
    labels: list[dict]
    live_promises: list[dict]
    durations: dict


def truth(w: Path) -> Truth:
    t = w / "_truth"
    return Truth(vendors=read_json(t / "vendors.json", allow_truth=True),
                 items=read_json(t / "items.json", allow_truth=True),
                 activities=read_json(t / "activities.json", allow_truth=True),
                 energization=read_json(t / "energization.json", allow_truth=True),
                 catalog=read_json(t / "catalog.json", allow_truth=True),
                 labels=read_jsonl(t / "doc_labels.jsonl", allow_truth=True),
                 live_promises=read_csv(t / "live_promises.csv", allow_truth=True),
                 durations=read_json(t / "durations.json", allow_truth=True))


# ------------------------------------------------------------------ per-seed runner
def _run_one(fn: Callable[[int], dict], seed: int) -> tuple[int, dict]:
    try:
        return seed, fn(seed)
    except Exception as exc:  # one bad seed must not kill the eval; it is reported
        return seed, {"error": f"{type(exc).__name__}: {exc}", "trace": traceback.format_exc(limit=6)[-2000:]}


def run_seeds(name: str, fn: Callable[[int], dict], seeds: Iterable[int], workers: int | None = None,
              force: bool = False, log: Callable[[str], None] = print) -> dict[int, dict]:
    """fn(seed) → JSON-able dict, cached per seed under reports/<name>/seeds/."""
    cache = REPORTS / name / "seeds"
    cache.mkdir(parents=True, exist_ok=True)
    seeds = list(seeds)
    out: dict[int, dict] = {}
    todo = []
    for s in seeds:
        p = cache / f"{s}.json"
        if p.exists() and not force:
            out[s] = json.loads(p.read_text(encoding="utf-8"))
        else:
            todo.append(s)
    # each worker holds a fitted world (~0.5–1 GB peak): default to a few, override with ERS_EVAL_WORKERS
    workers = workers or int(os.environ.get("ERS_EVAL_WORKERS", 0)) or max(1, min(len(todo), 3,
                                                                                   (os.cpu_count() or 2) - 2))
    if todo:
        log(f"[{name}] {len(todo)} seed(s) to run on {workers} worker(s); {len(out)} cached")
    if workers == 1:
        results = (_run_one(fn, s) for s in todo)
        for s, r in results:
            _store(cache, s, r, out, log, name)
    elif todo:
        with ProcessPoolExecutor(max_workers=workers) as ex:
            futs = [ex.submit(_run_one, fn, s) for s in todo]
            for f in as_completed(futs):
                s, r = f.result()
                _store(cache, s, r, out, log, name)
    return {s: out[s] for s in seeds}


def _store(cache: Path, s: int, r: dict, out: dict, log, name: str) -> None:
    out[s] = r
    if "error" in r:
        log(f"[{name}] seed {s} FAILED: {r['error']}")
        return  # failures are not cached
    (cache / f"{s}.json").write_text(json.dumps(r, default=_json_default), encoding="utf-8")
    log(f"[{name}] seed {s} done")


def _json_default(o: Any):
    if isinstance(o, (np.floating, np.integer)):
        return o.item()
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, date):
        return o.isoformat()
    raise TypeError(type(o))


def ok_results(res: dict[int, dict]) -> dict[int, dict]:
    return {s: r for s, r in res.items() if "error" not in r}


# ------------------------------------------------------------------ reporting
def out_dir(name: str) -> Path:
    d = REPORTS / name
    d.mkdir(parents=True, exist_ok=True)
    return d


def write_report(name: str, summary: dict, table_md: str) -> Path:
    d = out_dir(name)
    (d / "summary.json").write_text(json.dumps(summary, indent=2, default=_json_default), encoding="utf-8")
    (d / "table.md").write_text(table_md.rstrip() + "\n", encoding="utf-8")
    return d


def md_table(header: list[str], rows: list[list[Any]]) -> str:
    def fmt(x):
        if isinstance(x, float):
            return f"{x:.3g}" if abs(x) < 1000 else f"{x:,.0f}"
        return str(x)
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    lines += ["| " + " | ".join(fmt(x) for x in r) + " |" for r in rows]
    return "\n".join(lines)


def money(x: float) -> str:
    a = abs(x)
    s = "−" if x < 0 else ""
    if a >= 1e6:
        return f"{s}${a / 1e6:.2f}M"
    if a >= 1e3:
        return f"{s}${a / 1e3:.0f}k"
    return f"{s}${a:.0f}"


def verdict(passed: bool | None) -> str:
    return "PASS" if passed else ("n/a" if passed is None else "FAIL")


# palette (dataviz reference instance; validated categorical order, status red for "risk")
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
INK, INK2, GRID, AXIS, RISK = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#dc3c3d"


def plt_style():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({
        "figure.dpi": 150, "savefig.dpi": 150, "savefig.bbox": "tight", "font.size": 10,
        "font.family": ["Segoe UI", "DejaVu Sans", "sans-serif"], "axes.edgecolor": AXIS,
        "axes.labelcolor": INK2, "axes.titlecolor": INK, "axes.titleweight": "semibold", "axes.titlesize": 11,
        "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.color": GRID,
        "grid.linewidth": 0.8, "xtick.color": INK2, "ytick.color": INK2, "legend.frameon": False,
        "axes.prop_cycle": matplotlib.cycler(color=SERIES), "lines.linewidth": 2.0,
    })
    return plt
