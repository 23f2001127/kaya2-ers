"""E8 Resilience: does the system survive a crash mid-replay? (MD §10)

Per world: replay the event stream week by week with auto-approval (so actions get committed), once without
interruption and once killed at a random event (process exit, no clean-up) and restarted. The two final stores must
have the same state fingerprint (entities, approvals, processed-event keys) and no duplicated action or approval.

Pass bar: identical state; 0 duplicate actions.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

from ers.eval.common import md_table, ok_results, parse_seeds, run_seeds, verdict, world, write_report

NAME = "e8"


def _cmd(w: Path, db: Path, extra=()) -> list[str]:
    return [sys.executable, "-m", "ers.cli", "replay", "--world", str(w), "--db", str(db), "--step", "week",
            "--profile", "tiny", "--backend", "rules", "--auto-approve", *extra]


def per_seed(seed: int) -> dict:
    from ers.common.io import read_json, read_jsonl
    from ers.common.rng import child_rng
    from ers.pipeline import state as ST
    from ers.state.repo import Repo
    w = world(seed)
    n_events = len(read_jsonl(w / "events" / "stream.jsonl"))
    kill = int(child_rng(seed, "e8-kill").integers(3, max(4, n_events - 3)))
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "ERS_LLM_BACKEND": "rules"}
    with tempfile.TemporaryDirectory() as d:
        a, b = Path(d) / "a.db", Path(d) / "b.db"
        r = subprocess.run(_cmd(w, a), capture_output=True, text=True, env=env, timeout=3600)
        if r.returncode != 0:
            raise RuntimeError(f"uninterrupted replay failed: {r.stderr[-800:]}")
        k = subprocess.run(_cmd(w, b, ["--kill-after", str(kill)]), capture_output=True, text=True, env=env,
                           timeout=3600)
        r2 = subprocess.run(_cmd(w, b), capture_output=True, text=True, env=env, timeout=3600)
        if r2.returncode != 0:
            raise RuntimeError(f"restart failed: {r2.stderr[-800:]}")
        pid = read_json(w / "project.json")["project_id"]
        ra, rb = Repo(a), Repo(b)
        out = {"seed": seed, "n_events": n_events, "killed_after": kill, "kill_exit_code": k.returncode,
               "identical_state": ST.state_hash(ra, pid) == ST.state_hash(rb, pid)}
        for tag, repo in (("uninterrupted", ra), ("restarted", rb)):
            commits = repo.list("commitments", pid)
            apr = repo.approvals(pid)
            out[tag] = {"commitments": len(commits),
                        "duplicate_actions": len(commits) - len({c["action"]["action_id"] for c in commits}),
                        "approvals": len(apr), "duplicate_approvals": len(apr) - len({x["approval_id"] for x in apr}),
                        "runs": repo.count("runs", pid)}
        ra.close()
        rb.close()
    return out


def aggregate(res: dict[int, dict]) -> dict:
    ok = ok_results(res)
    ident = [r["identical_state"] for r in ok.values()]
    dups = sum(r[t]["duplicate_actions"] + r[t]["duplicate_approvals"] for r in ok.values()
               for t in ("uninterrupted", "restarted"))
    crashed = all(r["kill_exit_code"] == 3 for r in ok.values())
    return {"n_seeds": len(ok), "failed_seeds": sorted(set(res) - set(ok)), "identical": int(sum(ident)),
            "duplicates": dups, "all_kills_crashed": crashed,
            "commitments_total": sum(r["restarted"]["commitments"] for r in ok.values()),
            "pass": bool(ok) and all(ident) and dups == 0 and crashed and not (set(res) - set(ok))}


def run(seeds: str = "10000-10004", workers: int | None = None, force: bool = False) -> dict:
    res = run_seeds(NAME, per_seed, parse_seeds(seeds), workers, force)
    s = aggregate(res)
    ok = ok_results(res)
    rows = [[sd, r["n_events"], r["killed_after"], "yes" if r["identical_state"] else "NO",
             r["restarted"]["commitments"], r["restarted"]["duplicate_actions"] + r["restarted"]["duplicate_approvals"]]
            for sd, r in sorted(ok.items())]
    md = [f"# E8 Resilience ({s['n_seeds']} worlds, weekly replay, killed at a random event)", "",
          f"**Pass bar** (identical state after restart; 0 duplicate actions): **{verdict(s['pass'])}**", "",
          md_table(["Seed", "Events", "Killed after", "Identical state", "Commitments", "Duplicates"], rows), "",
          "Each crash is a hard process exit (`os._exit`) between two events; the restart resumes from the stored "
          "cursor. Every event is applied and marked processed in one transaction, approvals are keyed by "
          "idempotency key, and a period's run is stored before the period is marked done."]
    write_report(NAME, s, "\n".join(md))
    return s
