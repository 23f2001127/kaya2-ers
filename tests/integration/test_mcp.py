"""T5.6: MCP smoke tests: list tools on every server and call each tool with fixtures (in process), plus one real
stdio round trip."""

import asyncio
import json
import os
import sys

import pytest
from mcp import Client, StdioServerParameters

from ers.common.io import read_json
from ers.mcp_servers.suite import SERVERS, build

SMALL = {"n_scenarios": 500, "shapley_scenarios": 200, "shapley_permutations": 6, "seed": 1}
EXPECTED = {
    "ers-extractor": {"extract_promises", "link_reference"},
    "ers-forecaster": {"fit_forecaster", "forecast_lead_time", "order_by_date", "explain_forecast"},
    "ers-reliability": {"score_vendor", "adjust_promise", "fuse_belief", "update_with_actual"},
    "ers-simulator": {"simulate_energization", "attribute_risk", "compare_correlation", "what_if"},
    "ers-planner": {"recommend_recovery", "plan_chases", "evaluate_plan"},
    "ers-award": {"risk_adjusted_award"},
}


def _env(result) -> dict:
    return json.loads(result.content[0].text)


def _j(x):
    if isinstance(x, list):
        return [_j(v) for v in x]
    return x.model_dump(mode="json") if hasattr(x, "model_dump") else x


async def _call(server, tool, args):
    async with Client(server) as c:
        return _env(await c.call_tool(tool, args))


def call(server_name, tool, args):
    return asyncio.run(_call(build(server_name), tool, args))


def test_every_server_lists_its_tools():
    async def names(n):
        async with Client(build(n)) as c:
            return {t.name for t in (await c.list_tools()).tools}, (await c.list_tools()).tools
    for n, want in EXPECTED.items():
        got, tools = asyncio.run(names(n))
        assert got == want, n
        assert all("needs_human" in t.description and "provenance" in t.description for t in tools)
    suite, _ = asyncio.run(names("ers-suite"))
    assert set().union(*EXPECTED.values()) <= suite
    assert {"run_pipeline", "get_project_status", "list_review_tasks", "resolve_review_task", "approve_action"} <= suite
    assert set(SERVERS) == set(EXPECTED) | {"ers-suite"}


@pytest.fixture(scope="module")
def inline(world_inputs, world42):
    p, items, acts, beliefs, fm, rm, cat = world_inputs
    return {"project": _j(p), "items": _j(items), "activities": _j(acts), "beliefs": _j(beliefs), "catalog": _j(cat),
            "history_ref": str(world42), "world": world42}


def _ok(env):
    assert env["provenance"], env
    assert "error" not in (env["result"] if isinstance(env["result"], dict) else {}), env.get("human_reason")
    return env


def test_specialist_tools_with_inline_fixtures(inline):
    w, h = inline["world"], inline["history_ref"]
    item = inline["items"][1]
    as_of = inline["project"]["as_of"]
    vendors = read_json(w / "vendors.json")
    docs = [json.loads(line) for line in (w / "documents" / "documents.jsonl").read_text(encoding="utf-8").splitlines()][:3]
    ext = _ok(call("extractor", "extract_promises", {"documents": docs, "items": inline["items"], "vendors": vendors,
                                                     "backend": "rules"}))
    assert ext["result"]["events"]
    _ok(call("extractor", "link_reference", {"text": f"status of {item['item_id']}", "items": inline["items"],
                                             "vendors": vendors}))
    fc = _ok(call("forecaster", "forecast_lead_time", {"item": item, "as_of": as_of, "history_ref": h}))
    _ok(call("forecaster", "explain_forecast", {"item": item, "history_ref": h}))
    _ok(call("forecaster", "order_by_date", {"item": item, "roj_date": item["roj_date"], "as_of": as_of,
                                             "history_ref": h}))
    _ok(call("reliability", "score_vendor", {"vendor_id": item["vendor_id"], "history_ref": h}))
    ev = ext["result"]["events"][0]
    adj = _ok(call("reliability", "adjust_promise", {"promise_event": ev, "as_of": as_of, "history_ref": h}))
    ref = next(iter(fc["result"]["stages"].values()))
    _ok(call("reliability", "fuse_belief", {"promise_dist": adj["result"], "reference_dist": ref}))
    base = {k: inline[k] for k in ("project", "beliefs", "activities")}
    sim = _ok(call("simulator", "simulate_energization", {**base, "settings": SMALL, "items": inline["items"]}))
    assert 0 <= sim["result"]["p_on_time"] <= 1
    top = sim["result"]["item_risk"][0]["item_id"]
    _ok(call("simulator", "what_if", {**base, "overrides": {top: 14}, "settings": SMALL}))
    plan = _ok(call("planner", "evaluate_plan", {**base, "action_ids": [inline["catalog"][0]["action_id"]],
                                                 "catalog": inline["catalog"], "history_ref": h}))
    assert plan["result"]["n_scenarios"] > 0
    bad = call("planner", "evaluate_plan", {**base, "action_ids": ["act_not_in_catalog"],
                                            "catalog": inline["catalog"], "history_ref": h})
    assert bad["needs_human"] and "not in the input catalog" in bad["result"]["error"]   # rule 5, no crash


@pytest.mark.slow
def test_suite_project_tools(world42, tmp_path, monkeypatch):
    monkeypatch.setenv("ERS_DB_PATH", str(tmp_path / "suite.db"))
    monkeypatch.setenv("ERS_GENERATED_DIR", str(world42.parent))
    monkeypatch.setenv("ERS_LLM_BACKEND", "rules")
    pid = read_json(world42 / "project.json")["project_id"]
    run = _ok(call("suite", "run_pipeline", {"project_id": pid}))
    status = _ok(call("suite", "get_project_status", {"project_id": pid}))
    assert status["result"]["last_run_id"] == run["result"]["run_id"]
    tasks = _ok(call("suite", "list_review_tasks", {"project_id": pid}))
    if tasks["result"]:
        t = tasks["result"][0]["task_id"]
        r = _ok(call("suite", "resolve_review_task", {"project_id": pid, "task_id": t, "resolution": "checked",
                                                      "resolver": "pm"}))
        assert r["result"]["status"] == "RESOLVED"
    chosen = run["result"]["plan"]["chosen"]
    if chosen:
        args = {"project_id": pid, "approval_id": chosen[0]["approval_id"], "approver": "pm", "decision": "APPROVE",
                "idempotency_key": "k1"}
        a1, a2 = _ok(call("suite", "approve_action", args)), _ok(call("suite", "approve_action", args))
        assert not a1["result"]["replayed"] and a2["result"]["replayed"]
    as_of = read_json(world42 / "project.json")["as_of"]
    awarded = {i["item_id"] for i in read_json(world42 / "items.json") if i["vendor_id"]}
    tag = next(r["item_id"] for r in run["result"]["risk"]["item_risk"] if r["item_id"] in awarded)
    txt = f"Hello,\n\nWe now expect delivery for {tag} on 15 March 2031, which changes our last update.\n\nRegards"
    diff = _ok(call("suite", "ingest_document", {"project_id": pid, "text": txt, "sender": "pm@owner.example"}))
    assert diff["result"]["new_events"][0]["item_id"] == tag
    assert diff["result"]["p_on_time"]["after"] < diff["result"]["p_on_time"]["before"]   # a 2031 date can only hurt
    assert as_of


@pytest.mark.slow
def test_stdio_round_trip(world42):
    params = StdioServerParameters(command=sys.executable, args=["-m", "ers.cli", "mcp", "reliability"],
                                   env={**os.environ, "PYTHONIOENCODING": "utf-8"})

    async def go():
        async with Client(params) as c:
            names = {t.name for t in (await c.list_tools()).tools}
            r = await c.call_tool("score_vendor", {"vendor_id": "ven_a", "history_ref": str(world42)})
            return names, _env(r)
    names, env = asyncio.run(asyncio.wait_for(go(), timeout=180))
    assert names == EXPECTED["ers-reliability"] and env["result"]["vendor_id"] == "ven_a"
