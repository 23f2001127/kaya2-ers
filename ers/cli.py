"""`ers` command line (T0.5). Subcommands are filled in as each phase lands."""

from __future__ import annotations

import sys
from pathlib import Path

import typer

# Windows consoles (cp1252) cannot print every character in help text or a rationale; never crash on output.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(errors="replace")

app = typer.Typer(no_args_is_help=True, add_completion=False, help="FirstPower: Energization Risk Suite (ERS)")
schema_app = typer.Typer(no_args_is_help=True, help="Shared schema utilities")
app.add_typer(schema_app, name="schema")


@schema_app.command("export")
def schema_export(out: Path = typer.Option(Path("schemas"), help="output folder"),
                  mode: str = typer.Option("validation", help="validation (inputs) | serialization (API output)"),
                  ts_compat: bool = typer.Option(False, help="draft-07 tuples for TypeScript generators")) -> None:
    """Write schemas/<Model>.json for every shared model."""
    from ers.schema.export import export_schemas

    paths = export_schemas(out, mode=mode, ts_compat=ts_compat)
    typer.echo(f"wrote {len(paths)} schemas to {out}")


@app.command("export-schemas")
def export_schemas_cmd(out: Path = typer.Option(Path("schemas"))) -> None:
    """Alias of `ers schema export`."""
    schema_export(out)


@app.command()
def generate(seed: int = typer.Option(42), out: Path = typer.Option(Path("data/generated"))) -> None:
    """Generate a synthetic project world (with hidden truth) from a seed."""
    from ers.generator.world import generate_world

    path = generate_world(seed, out)
    typer.echo(f"wrote {path}")


def _world(project: str | None, world: Path | None) -> Path:
    if world is not None:
        return world
    from ers.common.config import ROOT, get_settings
    return ROOT / get_settings().paths.generated / str(project)


def _repo(db: Path | None):
    from ers.pipeline.project import open_repo
    return open_repo(db)


def _config(profile: str, seed: int):
    from ers.pipeline.project import config
    return config(profile, seed)


def _llm(backend: str | None):
    from ers.specialists.extractor.local import get_llm
    return get_llm(backend)


@app.command()
def pipeline(project: str = typer.Option(None, help="project id under data/generated"),
             world: Path = typer.Option(None, help="world folder (instead of --project)"),
             seed: int = typer.Option(0), db: Path = typer.Option(None), profile: str = typer.Option("full"),
             backend: str = typer.Option(None, help="S1 backend: auto | ollama | rules | anthropic"),
             dump_fixtures: Path = typer.Option(None, "--dump-fixtures",
                                                help="also write dashboard fixtures to this folder")) -> None:
    """Run all specialists once on a project (initializes its state on first use)."""
    from ers.pipeline import state as ST
    from ers.pipeline.run import run_pipeline

    repo = _repo(db)
    pid = ST.init_project(_world(project, world), repo)
    env = run_pipeline(pid, repo=repo, config=_config(profile, seed), llm=_llm(backend))
    r = env.result
    typer.echo(f"{r.run_id}  as of {r.as_of}  P(on time) {r.risk.p_on_time:.2f}  P50 {r.risk.quantile_dates['p50']}  "
               f"E[delay cost] ${r.risk.expected_delay_cost:,.0f}")
    for c in (r.plan.chosen if r.plan else []):
        typer.echo(f"  action: {c.rationale}")
    for c in r.chases:
        typer.echo(f"  call:   {c.question} (EVOI ${c.evoi:,.0f})")
    if env.needs_human:
        typer.echo(f"  needs human: {env.human_reason}")
    if dump_fixtures is not None:
        from ers.api.fixtures import dump
        from ers.api.service import ProjectAPI
        paths = dump(ProjectAPI(repo, profile=profile if profile != "tiny" else "fast"), pid, dump_fixtures)
        typer.echo(f"wrote {len(paths)} fixture files to {dump_fixtures}")


@app.command()
def replay(project: str = typer.Option(None), world: Path = typer.Option(None),
           until: str = typer.Option(None, help="YYYY-MM-DD"), step: str = typer.Option("day", help="day | week"),
           seed: int = typer.Option(0), db: Path = typer.Option(None), profile: str = typer.Option("fast"),
           backend: str = typer.Option(None), auto_approve: bool = typer.Option(False),
           kill_after: int = typer.Option(None, help="simulate a crash after N events (resilience test)")) -> None:
    """Stream the project's events in time order (resumable: restart continues where it stopped)."""
    from datetime import date

    from ers.pipeline.replay import replay as run_replay

    def show(env) -> None:
        r = env.result
        typer.echo(f"{r.as_of}  {r.run_id}  P(on time) {r.risk.p_on_time:.2f}  "
                   f"E[delay cost] ${r.risk.expected_delay_cost:,.0f}  tasks {len(r.review_tasks)}")

    rep = run_replay(_world(project, world), _repo(db), until=date.fromisoformat(until) if until else None,
                     step=step, config=_config(profile, seed), llm=_llm(backend), auto_approve=auto_approve,
                     kill_after=kill_after, on_run=show)
    typer.echo(f"processed {rep.processed} events, skipped {rep.skipped} already processed; {len(rep.runs)} runs; "
               f"as of {rep.as_of}")


@app.command()
def api(port: int = typer.Option(8000), host: str = typer.Option("127.0.0.1"),
        db: Path = typer.Option(None, help="state store (default: settings / ERS_DB_PATH)"),
        profile: str = typer.Option("fast", help="pipeline profile for runs started from the UI: fast | full")
        ) -> None:
    """Serve the dashboard API (FastAPI) at http://HOST:PORT (docs at /docs)."""
    import os

    import uvicorn
    if db is not None:
        os.environ["ERS_DB_PATH"] = str(db)
    os.environ["ERS_API_PROFILE"] = profile
    from ers.api.app import app as fastapi_app
    uvicorn.run(fastapi_app, host=host, port=port, log_level="info")


@app.command("dump-fixtures")
def dump_fixtures(project: str = typer.Option("proj_42"), out: Path = typer.Option(Path("web/src/fixtures")),
                  db: Path = typer.Option(None), profile: str = typer.Option("fast")) -> None:
    """Write every dashboard GET response for a project to JSON (offline UI mode and UI tests)."""
    from ers.api.fixtures import dump
    from ers.api.service import ProjectAPI
    paths = dump(ProjectAPI(_repo(db), profile=profile), project, out)
    typer.echo(f"wrote {len(paths)} fixture files to {out}")


@app.command()
def mcp(server: str = typer.Argument("suite"), transport: str = typer.Option("stdio", help="stdio | http"),
        port: int = typer.Option(8765), host: str = typer.Option("127.0.0.1")) -> None:
    """Run an MCP server: suite | extractor | forecaster | reliability | simulator | planner | award."""
    import os

    import anyio

    from ers.audit.log import set_caller
    from ers.mcp_servers.suite import build

    set_caller(os.environ.get("ERS_CALLER") or f"mcp:{server}")
    srv = build(server)
    if transport == "stdio":
        anyio.run(srv.run_stdio_async)
    elif transport == "http":
        typer.echo(f"ers-{server} on http://{host}:{port}/mcp", err=True)
        anyio.run(lambda: srv.run_streamable_http_async(host=host, port=port))
    else:
        raise typer.BadParameter("transport must be stdio or http")


@app.command("eval")
def eval_cmd(name: str = typer.Argument(..., help="e1..e8, all, or final (rebuild reports/final only)"),
             seeds: str = typer.Option(None, help="e.g. 10000-10049 (default: each eval's own range)"),
             workers: int = typer.Option(None, help="parallel worker processes (default 3; ERS_EVAL_WORKERS)"),
             force: bool = typer.Option(False, help="recompute cached per-seed results")) -> None:
    """Run an evaluation on held-out seeds; results in reports/<eval>/ and reports/final/."""
    from ers.eval.run_all import EVALS, run_all, run_eval, write_final
    if name == "all":
        run_all(seeds, workers, force, log=typer.echo)
    elif name == "final":
        typer.echo(write_final())
    elif name in EVALS:
        s = run_eval(name, seeds, workers, force)
        write_final()
        typer.echo(f"{name}: {'PASS' if s.get('pass') else 'FAIL'}  (reports/{name}/table.md)")
    else:
        raise typer.BadParameter(f"choose one of {', '.join(EVALS)}, all, final")


@app.command("lint-data")
def lint_data(world: Path = typer.Option(None, help="one world folder (default: every world in data/generated)"),
              strict: bool = typer.Option(False, help="treat unverified benchmark sources as errors")) -> None:
    """Check the data rules: (synthetic) labels, footers, .example e-mail, no real brands, cited benchmarks."""
    from ers.common.config import ROOT
    from ers.generator.lint import lint_benchmarks, lint_world
    from ers.pipeline.project import generated_dir
    worlds = [world] if world else sorted(p for p in generated_dir().iterdir() if (p / "project.json").exists())
    errors = [e for w in worlds for e in lint_world(w)]
    b_err, b_warn = lint_benchmarks(ROOT / "data" / "benchmarks" / "lead_times.yaml", strict)
    errors += b_err
    for m in b_warn:
        typer.echo(f"warning: {m}")
    for m in errors:
        typer.echo(f"error: {m}")
    typer.echo(f"{len(worlds)} world(s) checked: {len(errors)} error(s), {len(b_warn)} warning(s)")
    if errors:
        raise typer.Exit(code=1)


@app.command()
def demo(seed: int = typer.Option(42), port: int = typer.Option(8000),
         profile: str = typer.Option("full", help="profile of the first run: full | fast"),
         weeks: int = typer.Option(0, help="also replay this many weeks of vendor events (fills the timeline)"),
         db: Path = typer.Option(None, help="demo store (default state/demo_<seed>.db, wiped first)"),
         backend: str = typer.Option(None, help="S1 backend: auto | ollama | rules"),
         web: bool = typer.Option(True, help="also start the Vite dashboard if web/node_modules exists"),
         serve: bool = typer.Option(True, help="start the API after the run (--no-serve: run and exit)")) -> None:
    """Fresh world from the seed -> fit S2/S3 on its history -> live pipeline run -> API (+ dashboard)."""
    from ers.pipeline import demo as D
    rep = D.prepare(seed, db=db, profile=profile, weeks=weeks, backend=backend, log=typer.echo)
    typer.echo("")
    for line in rep.summary:
        typer.echo(f"  {line}")
    typer.echo("")
    for line in D.connect_lines(rep, port):
        typer.echo(line)
    if not serve:
        return
    proc = D.start_web(log=typer.echo) if web else None
    typer.echo("\nServing the API (Ctrl+C to stop).")
    try:
        D.serve(rep, port)
    finally:
        if proc is not None:
            D.stop(proc)


if __name__ == "__main__":
    app()
