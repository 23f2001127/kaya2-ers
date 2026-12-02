from datetime import UTC, datetime

import pytest

from ers.audit.log import add_sink, audited, clear_sinks
from ers.common.provenance import model
from ers.schema import ApprovalRecord, Provenance
from ers.state.idempotency import make_key
from ers.state.repo import Repo


@pytest.fixture
def repo(tmp_path):
    r = Repo(tmp_path / "ers.db")
    yield r
    r.close()


def test_put_get_round_trip(repo):
    p = model("x", "1")
    repo.put("meta", "proj_1", "a", p)
    assert repo.get("meta", "proj_1", "a", Provenance) == p
    repo.put("meta", "proj_1", "a", {"k": 2})
    assert repo.get("meta", "proj_1", "a") == {"k": 2}
    assert repo.count("meta", "proj_1") == 1
    with pytest.raises(ValueError):
        repo.put("nope", "proj_1", "a", {})


def test_once(repo):
    k = make_key("proj_1", "evt_9")
    assert repo.once(k, "proj_1") is True
    assert repo.once(k, "proj_1") is False
    assert repo.seen(k)


def test_approval_idempotent(repo):
    rec = ApprovalRecord(approval_id="apr_1", action_id="act_1", approver="pm", decision="APPROVE",
                         ts=datetime.now(UTC), idempotency_key="k1")
    first, _ = repo.record_approval("proj_1", "k1", "apr_1", "act_1", rec)
    second, stored = repo.record_approval("proj_1", "k1", "apr_1", "act_1", rec.model_copy(update={"approver": "x"}))
    assert first and not second
    assert ApprovalRecord.model_validate_json(stored).approver == "pm"
    assert len(repo.approvals("proj_1")) == 1


def test_persists_across_restart(tmp_path):
    path = tmp_path / "s.db"
    r1 = Repo(path)
    r1.once("k", "p")
    r1.close()
    r2 = Repo(path)
    assert r2.once("k", "p") is False
    r2.close()


def test_audited_writes_rows_and_reraises(repo):
    clear_sinks()
    add_sink(repo.audit)

    @audited("simulator", "ok_tool")
    def ok(x):
        return x * 2

    @audited("simulator", "bad_tool")
    def bad():
        raise RuntimeError("boom")

    assert ok(3) == 6
    with pytest.raises(RuntimeError):
        bad()
    rows = repo.audit_rows()
    clear_sinks()
    assert {r["tool"] for r in rows} == {"ok_tool", "bad_tool"}
    err = next(r for r in rows if r["tool"] == "bad_tool")
    assert "boom" in err["error"] and err["input_sha256"]
