"""T8.3: `ers demo` prepares a fresh world, fits on its history and stores a live run (no servers started)."""

from ers.pipeline import demo as D


def test_demo_prepare_is_fresh(tmp_path, monkeypatch):
    monkeypatch.setenv("ERS_GENERATED_DIR", str(tmp_path / "generated"))
    monkeypatch.setenv("ERS_LLM_BACKEND", "rules")
    monkeypatch.delenv("ERS_DB_PATH", raising=False)   # prepare() sets it; restored afterwards
    db = tmp_path / "demo.db"
    db.write_bytes(b"stale")            # wiped before the run
    rep = D.prepare(7, db=db, profile="tiny", log=lambda _: None)
    assert (tmp_path / "generated" / "proj_7" / "project.json").exists()
    assert rep.run_id.startswith("run_")
    assert [s for s, _ in rep.steps][0].startswith("generate world proj_7")
    assert any(line.startswith("as of ") for line in rep.summary)
    lines = D.connect_lines(rep, 8000)
    assert any("ers mcp suite" in x and "ERS_DB_PATH=" in x for x in lines)
    from ers.pipeline.project import latest, open_repo
    assert latest(open_repo(db, audit=False), "proj_7").run_id == rep.run_id
