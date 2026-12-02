"""T6.1: dashboard API over a real pipeline run (tiny profile, rule extractor, temporary store)."""

import json

import pytest
from fastapi.testclient import TestClient

from ers.api.app import create_app
from ers.api.service import ProjectAPI, bias_density
from ers.common.io import read_json
from ers.state.repo import Repo


@pytest.fixture(scope="module")
def client(world42, tmp_path_factory):
    mp = pytest.MonkeyPatch()
    mp.setenv("ERS_GENERATED_DIR", str(world42.parent))
    mp.setenv("ERS_LLM_BACKEND", "rules")
    repo = Repo(tmp_path_factory.mktemp("api") / "api.db")
    c = TestClient(create_app(ProjectAPI(repo, profile="tiny")))
    pid = read_json(world42 / "project.json")["project_id"]
    yield c, pid, repo
    mp.undo()


def _ok(r):
    assert r.status_code == 200, r.text
    body = r.json()
    assert {"result", "confidence", "needs_human", "provenance"} <= set(body)
    return body


def test_reads_are_envelopes_with_sources(client):
    c, pid, _ = client
    assert pid in {p["project_id"] for p in _ok(c.get("/projects"))["result"]}
    risk = _ok(c.get(f"/projects/{pid}/risk"))
    r = risk["result"]
    assert 0 <= r["risk"]["p_on_time"] <= 1 and risk["provenance"]
    bins = r["distribution"]["bins"]
    assert abs(sum(b["p"] for b in bins) - 1) < 1e-6
    # the histogram comes from the same samples as the headline probability
    on_time = sum(b["p"] for b in bins if b["on_time"])
    assert abs(on_time - r["risk"]["p_on_time"]) < 0.05
    status = _ok(c.get(f"/projects/{pid}/status"))["result"]
    assert status["last_run_id"] == r["run_id"]
    items = _ok(c.get(f"/projects/{pid}/items"))["result"]
    top = items[0]["item_id"]
    item = _ok(c.get(f"/projects/{pid}/items/{top}"))["result"]
    assert item["item"]["item_id"] == top and item["stage_bands"]
    for band in item["stage_bands"].values():
        assert band["p10"] <= band["p50"] <= band["p90"]
    vendors = _ok(c.get(f"/projects/{pid}/vendors"))["result"]
    assert vendors and all(v["density"] for v in vendors)
    assert _ok(c.get(f"/projects/{pid}/plan"))["result"]["run_id"] == r["run_id"]
    _ok(c.get(f"/projects/{pid}/chases"))
    award = _ok(c.get(f"/projects/{pid}/award", params={"risk_aversion": 0.5}))["result"]
    assert award["recommended_bid_id"] in {b["bid_id"] for b in award["bids"]}
    _ok(c.get(f"/projects/{pid}/review-tasks", params={"status": "ALL"}))
    _ok(c.get(f"/projects/{pid}/audit"))
    indep = _ok(c.get(f"/projects/{pid}/risk", params={"mode": "independent"}))
    assert indep["result"]["mode"] == "independent" and indep["warnings"]


def test_errors_are_clean(client):
    c, pid, _ = client
    assert c.get("/projects/nope/status").status_code == 404
    assert c.get(f"/projects/{pid}/items/NOPE").status_code == 404
    assert c.get("/documents/doc_nope").status_code == 404
    assert c.get(f"/projects/{pid}/risk", params={"mode": "bogus"}).status_code == 422
    assert c.post("/approvals/apr_nope", json={"approver": "pm", "decision": "APPROVE",
                                               "idempotency_key": "x"}).status_code == 404


def test_document_highlights_match_quotes(client):
    c, pid, repo = client
    ev = next(e for e in repo.list("promise_events", pid) if e["item_id"])
    d = _ok(c.get(f"/documents/{ev['doc_id']}", params={"project_id": pid}))["result"]
    text = d["document"]["text"]
    for h in d["highlights"]:
        assert text[h["start"]:h["end"]]
    h = next(h for h in d["highlights"] if h["event_id"] == ev["event_id"])
    assert text[h["start"]:h["end"]] == ev["raw_quote"] or ev["raw_quote"] in text


def test_approve_reruns_and_is_idempotent(client):
    c, pid, _ = client
    plan = _ok(c.get(f"/projects/{pid}/plan"))["result"]["plan"]
    pending = [a for a in plan["chosen"] if a["approval_status"] == "PENDING_APPROVAL"]
    if not pending:
        pytest.skip("no action recommended in this world at this budget")
    a = pending[0]
    body = {"approver": "pm", "decision": "APPROVE", "idempotency_key": "ui:test", "project_id": pid}
    first = _ok(c.post(f"/approvals/{a['approval_id']}", json=body))["result"]
    assert not first["replayed"] and first["rerun"]["run_id"]
    again = _ok(c.post(f"/approvals/{a['approval_id']}", json=body))["result"]
    assert again["replayed"] and again["rerun"] is None
    status = _ok(c.get(f"/projects/{pid}/status"))["result"]
    assert a["action_id"] in status["committed_actions"]
    assert status["last_run_id"] == first["rerun"]["run_id"]


def test_resolve_links_event_to_chosen_item(client):
    c, pid, repo = client
    tasks = _ok(c.get(f"/projects/{pid}/review-tasks"))["result"]
    t = next((t for t in tasks if t.get("event")), None)
    if t is None:
        pytest.skip("no event-backed review task")
    item = t["candidates"][0]["item_id"] if t.get("candidates") else t["event"]["item_id"]
    out = _ok(c.post(f"/review-tasks/{t['task_id']}/resolve",
                     json={"resolution": "checked with the vendor", "resolver": "pm", "item_id": item,
                           "project_id": pid}))["result"]
    assert out["status"] == "RESOLVED"
    ev = repo.get("promise_events", pid, t["event"]["event_id"])
    assert ev["item_id"] == item and "AMBIGUOUS_LINK" not in ev["flags"]
    assert any(p["source_type"] == "HUMAN" for p in ev["provenance"])
    assert t["task_id"] not in {x["task_id"] for x in _ok(c.get(f"/projects/{pid}/review-tasks"))["result"]}


def test_ingest_and_timeline(client, world42):
    c, pid, _ = client
    before = len(_ok(c.get(f"/projects/{pid}/timeline"))["result"])
    awarded = {i["item_id"] for i in read_json(world42 / "items.json") if i["vendor_id"]}
    tag = next(r["item_id"] for r in _ok(c.get(f"/projects/{pid}/items"))["result"] if r["item_id"] in awarded)
    txt = f"Hello,\n\nWe now expect delivery for {tag} on 15 March 2031, which changes our last update.\n\nRegards"
    diff = _ok(c.post(f"/projects/{pid}/documents", json={"text": txt, "sender": "pm@owner.example"}))["result"]
    assert diff["new_events"] and diff["p_on_time"]["after"] <= diff["p_on_time"]["before"]
    tl = _ok(c.get(f"/projects/{pid}/timeline"))["result"]
    assert len(tl) >= max(before, 1) and all(p["bins"] for p in tl)
    assert c.post(f"/projects/{pid}/documents", json={"text": ""}).status_code == 422


def test_fixture_dump(client, tmp_path):
    from ers.api.fixtures import dump
    _, pid, repo = client
    paths = dump(ProjectAPI(repo, profile="tiny"), pid, tmp_path, award_lambdas=(0.0,))
    names = {p.relative_to(tmp_path).as_posix() for p in paths}
    assert {"projects.json", f"{pid}/risk.json", f"{pid}/timeline.json", f"{pid}/award-0.json"} <= names
    assert any(n.startswith(f"{pid}/items/") for n in names)
    assert json.loads((tmp_path / pid / "risk.json").read_text(encoding="utf-8"))["result"]["distribution"]


def test_bias_density_is_a_density():
    import numpy as np
    pts = bias_density(0.2, 0.05, 3.0)
    xs, ys = np.array([p["x"] for p in pts]), np.array([p["density"] for p in pts])
    assert abs(np.trapezoid(ys, xs) - 1) < 0.03 and abs(xs[ys.argmax()] - 0.2) < 0.02
