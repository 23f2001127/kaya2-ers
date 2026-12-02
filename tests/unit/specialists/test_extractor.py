import os
from datetime import date, datetime

import pytest

from ers.common import provenance as prov
from ers.common.io import read_jsonl
from ers.schema import Confidence, Document, LinkResult, PromiseEvent
from ers.specialists.extractor import service as S1
from ers.specialists.extractor.conflicts import flag_conflicts
from ers.specialists.extractor.link import link, link_confidence
from ers.specialists.extractor.llm import FakeLLM, LLMStatement
from ers.specialists.extractor.registry import Registry
from ers.specialists.extractor.verify import resolve_rule, verify_quote

TEXT = "Hello team,\n\nWe can confirm   delivery of MVS-B-01\non 14 March 2027.\n\nRegards"


def test_verify_exact_whitespace_fuzzy_and_reject():
    (a, b), exact = verify_quote(TEXT, "We can confirm delivery of MVS-B-01 on 14 March 2027.")
    assert exact and TEXT[a:b].startswith("We can confirm") and TEXT[a:b].endswith("2027.")
    hit = verify_quote(TEXT, "We can confirm delivery of MVS-B-01 on 14 March 2027")  # missing period: exact sub
    assert hit is not None
    fuzzy = verify_quote(TEXT, "We can confirm delivery of MVS-B-01 on 14 Marhc 2027.")
    assert fuzzy is None or not fuzzy[1]
    assert verify_quote(TEXT, "We can confirm delivery of MVS-B-01 on 20 April 2027.") is None
    assert verify_quote(TEXT, "") is None


def test_date_rules():
    base = date(2026, 12, 1)  # a Tuesday
    assert resolve_rule("in 10 days", base)[0] == date(2026, 12, 11)
    assert resolve_rule("three weeks from today", base)[0] == date(2026, 12, 22)
    assert resolve_rule("two weeks from next Monday", base)[0] == date(2026, 12, 21)
    d, res, _ = resolve_rule("the end of January 2027", base)
    assert d == date(2027, 1, 29) and res == "VAGUE_RESOLVED"      # 31 Jan 2027 is a Sunday
    assert resolve_rule("mid-March", base)[0] == date(2027, 3, 15)
    assert resolve_rule("14 March 2027", base) is None


@pytest.fixture(scope="module")
def reg(world42) -> Registry:
    return Registry.from_world(world42)


def test_linker(reg):
    it = next(i for i in reg.items if i.po_id)
    lk, amb = link(f"update on {it.item_id}", reg)
    assert lk.candidates[0] == (it.item_id, 1.0) and not amb and "EXACT_TAG" in lk.method
    lk, amb = link(f"line {it.po_line} of {it.po_id}", reg)
    assert lk.candidates[0][0] == it.item_id and "PO_LINE" in lk.method and not amb
    unique = next(i for i in reg.items if sum(j.description == i.description for j in reg.items) == 1)
    lk, _ = link(f"the {unique.description} for {unique.attributes['hall']}", reg, unique.vendor_id)
    assert lk.candidates[0][0] == unique.item_id and "FUZZY_DESCRIPTION" in lk.method
    dup = next(i for i in reg.items if sum(j.description == i.description for j in reg.items) > 1)
    lk, amb = link(f"the {dup.description}", reg)
    assert amb  # several identical units: never guess
    assert link_confidence([("a", 0.9), ("b", 0.85)])[0] < link_confidence([("a", 0.9), ("b", 0.3)])[0]


def _ev(eid, doc, item, stated, promised):
    return PromiseEvent(event_id=eid, doc_id=doc, item_id=item, vendor_id="v", stage="ON_SITE",
                        promised_date=promised, stated_at=stated, horizon_days=float((promised - stated).days),
                        date_resolution="EXPLICIT", raw_quote="q", quote_span=(0, 1),
                        link=LinkResult(link_confidence=1.0), confidence=Confidence(score=1.0, basis="t"),
                        provenance=[prov.doc(doc)])


def test_conflict_detection():
    evs = [_ev("e1", "d1", "X", date(2027, 1, 1), date(2027, 6, 1)),
           _ev("e2", "d2", "X", date(2027, 1, 5), date(2027, 6, 20)),
           _ev("e3", "d3", "X", date(2027, 2, 1), date(2027, 8, 1)),
           _ev("e4", "d4", "Y", date(2027, 1, 2), date(2027, 9, 1))]
    out = {e.event_id: e.flags for e in flag_conflicts(evs)}
    assert "CONFLICT" in out["e1"] and "CONFLICT" in out["e2"]
    assert not out["e3"] and not out["e4"]


def _docs(world, n=None):
    docs = [Document.model_validate(d) for d in read_jsonl(world / "documents" / "documents.jsonl")]
    return docs[:n] if n else docs


def test_no_unverified_quote_reaches_output_and_failures_continue(world42, reg):
    docs = _docs(world42)
    labels = read_jsonl(world42 / "_truth" / "doc_labels.jsonl", allow_truth=True)
    fake = FakeLLM.from_labels(labels)
    # inject hallucinations: paraphrased quotes and an invented one
    by_doc = {k: list(v) for k, v in fake.by_doc.items()}
    target = docs[0].doc_id
    by_doc[target] = by_doc.get(target, []) + [
        LLMStatement(quote="The vendor promised everything ships next Friday for sure.", event_type="PROMISE",
                     stage="ON_SITE", item_ref_text="MTX-X-01", date_text="next Friday", resolved_date="2026-12-11",
                     date_resolution="RELATIVE_RESOLVED", conditional=False, retraction=False)]
    fake = FakeLLM(by_doc, fail_docs=frozenset({docs[1].doc_id}))
    env = S1.extract_promises(docs, reg, llm=fake)
    res = env.result
    texts = {d.doc_id: d.text for d in docs}
    assert res.events
    for ev in res.events:
        a, b = ev.quote_span
        assert texts[ev.doc_id][a:b] == ev.raw_quote          # every quote is a verified substring
        assert ev.provenance[0].source_type == "DOCUMENT" and ev.provenance[0].quote == ev.raw_quote
        c = ev.confidence.components
        assert ev.confidence.score == pytest.approx(c["c_date"] * c["c_quote"] * c["c_link"], abs=1e-6)
    assert any(r.reason == "REJECTED_UNVERIFIED_QUOTE" for r in res.rejected)
    assert any(r.reason == "EXTRACTION_FAILED" and r.doc_id == docs[1].doc_id for r in res.rejected)
    assert any(t.kind == "EXTRACTION_FAILED" for t in res.review_tasks)
    assert env.llm_usage is not None and env.llm_usage.input_tokens > 0


def test_link_reference_envelope(reg):
    it = reg.items[0]
    env = S1.link_reference(f"Status of {it.item_id}", reg)
    assert env.result.candidates[0][0] == it.item_id and not env.needs_human


@pytest.mark.live
def test_live_claude_extraction(world42, reg):
    if not os.environ.get("ANTHROPIC_API_KEY"):
        pytest.skip("no ANTHROPIC_API_KEY")
    docs = [d for d in _docs(world42) if d.kind in ("EMAIL", "CALL_TRANSCRIPT", "VENDOR_LETTER")][:3]
    env = S1.extract_promises(docs, reg)
    texts = {d.doc_id: d.text for d in docs}
    for ev in env.result.events:
        assert texts[ev.doc_id][ev.quote_span[0]:ev.quote_span[1]] == ev.raw_quote
    assert env.llm_usage.output_tokens > 0
    print(env.llm_usage, datetime.now())


def test_rule_backend_extracts_without_any_model(world42, reg):
    from ers.specialists.extractor.local import RuleLLM, rule_statement
    base = date(2026, 12, 1)
    s = rule_statement("If we receive the signed change order by Saturday, January 9, 2027, delivery for UPS-C-04 "
                       "would be the end of February.", base)
    assert s.conditional and s.stage == "ON_SITE" and s.resolved_date == "2027-02-26"
    r = rule_statement("Please disregard the date we previously gave for FAT on CH-A-01; we will confirm a new "
                       "date shortly.", base)
    assert r.retraction and r.resolved_date is None and r.stage == "FAT"
    assert rule_statement("Can we move our weekly coordination call to Thursday?", base) is None
    assert rule_statement("Our accounts team will process the open credit memo by 14 March 2027.", base) is None
    env = S1.extract_promises(_docs(world42, 20), reg, llm=RuleLLM())
    assert env.result.events and env.llm_usage.est_cost_usd == 0.0


def test_auto_backend_falls_back_to_rules_without_ollama(monkeypatch):
    from ers.specialists.extractor import local
    monkeypatch.setenv("OLLAMA_HOST", "http://127.0.0.1:9")   # nothing listens there
    monkeypatch.delenv("ERS_LLM_BACKEND", raising=False)
    assert isinstance(local.get_llm(), local.RuleLLM)
    assert isinstance(local.get_llm("ollama"), local.OllamaLLM)
