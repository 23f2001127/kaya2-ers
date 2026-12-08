"""`ers demo --seed N` (T8.3): a fresh world, models fitted on its history, one live pipeline run, then the API.

Nothing is cached: the world is regenerated from the seed, S2/S3 are fitted in this process on the world's visible
history, and the run goes into a demo store (`state/demo_<seed>.db`) that is wiped first. Optionally the replay
advances the project a few weeks so the dashboard timeline has points, and the Vite dev server is started too.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from ers.common.config import ROOT


@dataclass
class DemoReport:
    project_id: str
    world: Path
    db: Path
    steps: list[tuple[str, float]] = field(default_factory=list)
    run_id: str = ""
    summary: list[str] = field(default_factory=list)


def _wipe(db: Path) -> None:
    for suffix in ("", "-wal", "-shm"):
        p = Path(f"{db}{suffix}")
        if p.exists():
            p.unlink()


def prepare(seed: int, db: Path | None = None, profile: str = "full", weeks: int = 0, backend: str | None = None,
            log: Callable[[str], None] = print) -> DemoReport:
    """Generate, fit, run (and optionally replay `weeks` weeks). Returns what happened and how long each step took."""
    from ers.generator.world import generate_world
    from ers.pipeline import project as PRJ
    from ers.pipeline import state as ST
    from ers.pipeline.replay import replay
    from ers.pipeline.run import run_pipeline
    from ers.specialists.extractor.local import get_llm
    from ers.specialists.forecaster.fit import fit_history as fit_s2
    from ers.specialists.reliability.model import fit_history as fit_s3

    db = (db or ROOT / "state" / f"demo_{seed}.db").resolve()
    db.parent.mkdir(parents=True, exist_ok=True)
    _wipe(db)
    os.environ["ERS_DB_PATH"] = str(db)

    def step(name: str, fn):
        t = time.perf_counter()
        out = fn()
        rep.steps.append((name, time.perf_counter() - t))
        log(f"  {name:<44} {rep.steps[-1][1]:6.1f} s")
        return out

    rep = DemoReport(f"proj_{seed}", PRJ.generated_dir() / f"proj_{seed}", db)
    log(f"FirstPower demo, seed {seed} (synthetic data)")
    step(f"generate world {rep.project_id} (fresh, no cache)", lambda: generate_world(seed, PRJ.generated_dir()))
    step("fit S2 lead-time model on its history", lambda: fit_s2(rep.world))
    step("fit S3 vendor reliability on its history", lambda: fit_s3(rep.world))
    repo = PRJ.open_repo(db)
    llm = get_llm(backend)
    step("load project into the state store", lambda: ST.init_project(rep.world, repo))
    env = step(f"run pipeline S1-S3-S2-S4-S5 ({profile} profile)",
               lambda: run_pipeline(rep.project_id, repo=repo, config=PRJ.config(profile, seed), llm=llm))
    r = env.result
    if weeks > 0:
        from datetime import timedelta
        until = r.as_of + timedelta(weeks=weeks)
        rr = step(f"replay {weeks} week(s) of vendor events (fast)",
                  lambda: replay(rep.world, repo, until=until, step="week", config=PRJ.config("fast", seed), llm=llm))
        r = PRJ.latest(repo, rep.project_id) or r
        log(f"  replayed {rr.processed} events, {len(rr.runs)} runs")
    rep.run_id = r.run_id
    k = r.risk
    rep.summary = [f"as of {r.as_of}: P(on time) {k.p_on_time:.0%} for target {k.target}; "
                   f"P50 {k.quantile_dates.get('p50')}, P80 {k.quantile_dates.get('p80')}",
                   f"expected delay cost ${k.expected_delay_cost:,.0f} (CVaR90 ${k.cvar90_delay_cost:,.0f})"]
    rep.summary += [f"proposed: {c.rationale}" for c in (r.plan.chosen if r.plan else [])[:4]]
    rep.summary += [f"call: {c.question} (EVOI ${c.evoi:,.0f})" for c in r.chases if c.evoi >= 1000][:3]
    rep.summary += [f"review queue: {len(r.review_tasks)} task(s)"] if r.review_tasks else []
    return rep


def connect_lines(rep: DemoReport, port: int) -> list[str]:
    repo_dir = ROOT.resolve().as_posix()
    db = rep.db.as_posix()
    return [f"Dashboard  http://localhost:5173/p/{rep.project_id}/energization",
            f"API        http://127.0.0.1:{port}/docs",
            "MCP (Claude Code, same store):",
            f"  claude mcp add ers-suite -e ERS_DB_PATH={db} -- uv run --directory {repo_dir} ers mcp suite",
            "MCP (any client, stdio):",
            f"  ERS_DB_PATH={db} uv run ers mcp suite"]


def start_web(log: Callable[[str], None] = print) -> subprocess.Popen | None:
    web = ROOT / "web"
    if not (web / "node_modules").exists():
        log("  web/node_modules missing: run `cd web && npm install && npm run dev` for the dashboard")
        return None
    npm = shutil.which("npm.cmd" if sys.platform == "win32" else "npm") or shutil.which("npm")
    if npm is None:
        log("  npm not found: install Node.js 20+ for the dashboard")
        return None
    return subprocess.Popen([npm, "run", "dev", "--", "--strictPort"], cwd=web, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)


def stop(proc: subprocess.Popen) -> None:
    """Stops the dev server and its children (npm starts node in a child process)."""
    if proc.poll() is not None:
        return
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
    else:
        proc.terminate()


def serve(rep: DemoReport, port: int, host: str = "127.0.0.1", profile: str = "fast") -> None:
    import uvicorn

    from ers.api.app import create_app
    from ers.api.service import ProjectAPI
    from ers.pipeline.project import open_repo
    uvicorn.run(create_app(ProjectAPI(open_repo(rep.db), profile=profile)), host=host, port=port, log_level="warning")
