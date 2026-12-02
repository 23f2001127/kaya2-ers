"""E8 / T4.4: kill the replayer mid-run, restart, and get exactly the state of an uninterrupted run."""

import os
import subprocess
import sys
from datetime import date, timedelta

import pytest

from ers.common.io import read_json
from ers.pipeline import state as ST
from ers.state.repo import Repo

DAYS = 9


def _cmd(world, db, until, extra=()):
    return [sys.executable, "-m", "ers.cli", "replay", "--world", str(world), "--db", str(db), "--until", until,
            "--profile", "tiny", "--backend", "rules", "--auto-approve", *extra]


@pytest.mark.slow
def test_kill_and_restart_matches_uninterrupted(world42, tmp_path):
    as_of = date.fromisoformat(read_json(world42 / "project.json")["as_of"])
    until = (as_of + timedelta(days=DAYS)).isoformat()
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "ERS_LLM_BACKEND": "rules"}
    a, b = tmp_path / "a.db", tmp_path / "b.db"
    r = subprocess.run(_cmd(world42, a, until), capture_output=True, text=True, env=env, timeout=900)
    assert r.returncode == 0, r.stderr[-2000:]
    k = subprocess.run(_cmd(world42, b, until, ["--kill-after", "4"]), capture_output=True, text=True, env=env,
                       timeout=900)
    assert k.returncode == 3, (k.returncode, k.stderr[-2000:])      # crashed mid-replay
    r2 = subprocess.run(_cmd(world42, b, until), capture_output=True, text=True, env=env, timeout=900)
    assert r2.returncode == 0, r2.stderr[-2000:]
    assert "skipped 4 already processed" in r2.stdout
    ra, rb = Repo(a), Repo(b)
    pid = read_json(world42 / "project.json")["project_id"]
    assert ST.state_hash(ra, pid) == ST.state_hash(rb, pid)
    # approvals did happen in this window, and none is duplicated
    assert len(ra.list("commitments", pid)) >= 1
    for repo in (ra, rb):
        commits = repo.list("commitments", pid)
        assert len(commits) == len({c["action"]["action_id"] for c in commits})
        approvals = repo.approvals(pid)
        assert len(approvals) == len({x["approval_id"] for x in approvals})
