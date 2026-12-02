from datetime import date

import pytest

from ers.pipeline import state as ST
from ers.pipeline.replay import apply_event
from ers.pipeline.run import PipelineConfig, extract_new, run_pipeline
from ers.schema import Item
from ers.specialists.extractor.local import RuleLLM
from ers.state.repo import Repo

TINY = PipelineConfig(seed=1, n_scenarios=400, shapley_scenarios=200, shapley_permutations=6,
                      planner={"greedy_scenarios": 300, "milp_scenarios": 40, "oos_scenarios": 400,
                               "milp_time_limit_s": 10}, chases=False)


@pytest.fixture()
def repo_pid(world42):
    repo = Repo(":memory:")
    return repo, ST.init_project(world42, repo)


def test_init_is_idempotent_and_hides_truth(repo_pid, world42):
    repo, pid = repo_pid
    n = repo.count("items", pid)
    assert ST.init_project(world42, repo) == pid and repo.count("items", pid) == n
    assert all("_truth" not in str(d.source_path) for d in ST.load(repo, pid).documents)


def test_run_pipeline_is_deterministic_and_cached(repo_pid):
    repo, pid = repo_pid
    a = run_pipeline(pid, repo=repo, config=TINY, llm=RuleLLM())
    b = run_pipeline(pid, repo=repo, config=TINY, llm=RuleLLM())
    assert a.result.run_id == b.result.run_id and b.confidence.components == {"c_cached": 1.0}
    assert a.result.risk.n_scenarios == 400 and repo.count("promise_events", pid) > 0
    assert a.provenance


def test_tool_failure_is_retried_on_next_run(repo_pid):
    repo, pid = repo_pid
    doc = ST.pending_documents(repo, pid)[0]
    apply_event(repo, pid, {"event_id": "x1", "kind": "TOOL_FAILURE", "ts": "2026-12-01T00:00:00",
                            "payload": {"doc_id": doc.doc_id}}, {})
    warnings = extract_new(repo, pid, RuleLLM())
    assert any(doc.doc_id in w for w in warnings)
    assert doc.doc_id in {d.doc_id for d in ST.pending_documents(repo, pid)}     # still queued
    assert extract_new(repo, pid, RuleLLM()) == []                                # retried, succeeds
    assert not ST.pending_documents(repo, pid)


def test_complete_stage_advances_chain(repo_pid):
    repo, pid = repo_pid
    it = next(i for i in repo.list("items", pid, Item) if i.stage_record("FABRICATION").status == "IN_PROGRESS")
    done = ST.complete_stage(it, "FABRICATION", date(2027, 3, 1))
    assert done.stage_record("FABRICATION").status == "COMPLETE"
    assert done.stage_record("FAT").status == "IN_PROGRESS" and done.stage_record("FAT").actual_start == date(2027, 3, 1)
    later = ST.complete_stage(done, "ON_SITE", date(2027, 4, 1))
    assert all(r.status == "COMPLETE" for r in later.stages)
