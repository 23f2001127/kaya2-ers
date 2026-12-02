"""S1 Evidence Extractor: service functions (T3.1.6, MD §7.1).

    extract_promises(documents, registry, thread_context=None) → Envelope[ExtractionResult]
    link_reference(text, registry)                             → Envelope[LinkResult]

Confidence per event = c_date · c_quote · c_link (never the LLM's own opinion). API failures and refusals mark the
document EXTRACTION_FAILED and the run continues with the remaining evidence.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from ers.audit.log import audited
from ers.common import provenance as prov
from ers.common.confidence import make_confidence
from ers.common.config import get_settings
from ers.common.envelope import make_envelope
from ers.common.io import sha256_of
from ers.schema import (
    Document,
    Envelope,
    ExtractionResult,
    LinkResult,
    LLMUsage,
    PromiseEvent,
    RejectedExtraction,
    ReviewTask,
)
from ers.specialists.extractor import prepass
from ers.specialists.extractor.conflicts import flag_conflicts
from ers.specialists.extractor.link import link
from ers.specialists.extractor.llm import ExtractionLLM, LLMRefusal, LLMStatement
from ers.specialists.extractor.registry import Registry
from ers.specialists.extractor.verify import parse_iso, resolve_rule, verify_quote

SPECIALIST = "extractor"
C_DATE = {"EXPLICIT": 0.95, "RELATIVE_RESOLVED": 0.85, "VAGUE_RESOLVED": 0.6, "UNRESOLVED": 0.0}
CHUNK_CHARS = 12_000


def _task(kind: str, reason: str, refs: list[str], when) -> ReviewTask:
    return ReviewTask(task_id="rt_" + sha256_of({"k": kind, "r": refs, "why": reason})[:12], kind=kind, reason=reason,
                      refs=refs, created_at=when, specialist=SPECIALIST)


def _resolve(st: LLMStatement, stated: date) -> tuple[date | None, str, str | None]:
    rule = resolve_rule(st.date_text, stated)
    if rule is not None:
        return rule[0], rule[1], rule[2]
    if st.date_resolution != "UNRESOLVED":
        d = parse_iso(st.resolved_date)
        if d is not None:
            return d, st.date_resolution, None
    return None, "UNRESOLVED", None


def _chunks(doc: Document) -> list[Document]:
    if len(doc.text) <= CHUNK_CHARS:
        return [doc]
    paras, out, cur = doc.text.split("\n\n"), [], ""
    for p in paras:
        if len(cur) + len(p) > CHUNK_CHARS and cur:
            out.append(cur)
            cur = cur[-500:]  # overlap
        cur += ("\n\n" if cur else "") + p
    out.append(cur)
    return [doc.model_copy(update={"text": t}) for t in out]


def statements_to_events(doc: Document, statements: Sequence[LLMStatement], reg: Registry, model_name: str,
                         thread_items: list[str]) -> tuple[list[PromiseEvent], list[RejectedExtraction],
                                                           list[ReviewTask]]:
    events, rejected, tasks = [], [], []
    stated = doc.received_at.date()
    sender_vendor = reg.vendor_of_sender(doc.sender)
    for st in statements:
        hit = verify_quote(doc.text, st.quote)
        if hit is None:
            rejected.append(RejectedExtraction(doc_id=doc.doc_id, reason="REJECTED_UNVERIFIED_QUOTE",
                                               detail="quote not found in the document text", raw_quote=st.quote))
            continue
        (a, b), exact = hit
        quote = doc.text[a:b]
        promised, resolution, rule = _resolve(st, stated)
        flags: list[str] = []
        if st.conditional:
            flags.append("CONDITIONAL")
        if st.retraction:
            flags.append("RETRACTION")
            promised, resolution = None, "UNRESOLVED" if promised is None else resolution
        if st.event_type == "PROMISE" and promised is not None and promised < stated:
            rejected.append(RejectedExtraction(doc_id=doc.doc_id, reason="REJECTED_PAST_COMMITMENT",
                                               detail=f"commitment date {promised} before message date {stated}",
                                               raw_quote=quote))
            continue
        if promised is None and not st.retraction and st.date_text:
            flags.append("AMBIGUOUS_DATE")
        lk, ambiguous = link(f"{st.item_ref_text} || {quote}", reg, sender_vendor, thread_items)
        item_id = None if ambiguous else lk.candidates[0][0]
        if ambiguous:
            flags.append("AMBIGUOUS_LINK")
        vendor_id = reg.by_tag[item_id].vendor_id if item_id else sender_vendor
        c_date = C_DATE[resolution] if promised is not None else (0.95 if st.retraction else 0.0)
        conf = make_confidence({"c_date": c_date, "c_quote": 1.0 if exact else 0.9, "c_link": lk.link_confidence},
                               "c_date (resolution) · c_quote (exact 1.0 / fuzzy 0.9) · c_link (margin-based)")
        stamp = prepass.timestamp_before(doc.text, a) if doc.kind == "CALL_TRANSCRIPT" else None
        note = f"date rule: {rule}" if rule else None
        provs = [prov.doc(doc.doc_id, span=(a, b), line=prepass.line_number(doc.text, a), quote=quote,
                          timestamp=stamp, note=note),
                 prov.model(model_name, "extraction", note="structured output; quote verified against the text")]
        ev = PromiseEvent(
            event_id="evt_" + sha256_of({"d": doc.doc_id, "s": [a, b], "st": st.stage})[:12], doc_id=doc.doc_id,
            item_id=item_id, vendor_id=vendor_id, stage=st.stage, event_type=st.event_type, promised_date=promised,
            stated_at=stated, horizon_days=float((promised - stated).days) if promised else None,
            date_resolution=resolution if promised is not None else "UNRESOLVED", date_text=st.date_text,
            raw_quote=quote, quote_span=(a, b), link=lk, flags=flags, confidence=conf, provenance=provs)
        events.append(ev)
        if item_id:
            thread_items.append(item_id)
        if ambiguous:
            tasks.append(_task("AMBIGUOUS_LINK", f"which item does \"{quote[:120]}\" refer to? candidates "
                               f"{[c for c, _ in lk.candidates[:3]]}", [doc.doc_id, ev.event_id], doc.received_at))
        if "AMBIGUOUS_DATE" in flags:
            tasks.append(_task("AMBIGUOUS_DATE", f"cannot resolve the date \"{st.date_text}\"",
                               [doc.doc_id, ev.event_id], doc.received_at))
    return events, rejected, tasks


@audited(SPECIALIST, "extract_promises")
def extract_promises(documents: Sequence[Document], registry: Registry,
                     thread_context: Sequence[PromiseEvent] | None = None, *, llm: ExtractionLLM | None = None
                     ) -> Envelope[ExtractionResult]:
    th = get_settings().thresholds
    if llm is None:
        from ers.specialists.extractor.local import get_llm
        llm = get_llm()
    summary = registry.summary()
    thread_items: dict[str, list[str]] = {}
    doc_thread = {}
    for ev in thread_context or []:
        if ev.item_id:
            thread_items.setdefault(ev.doc_id, []).append(ev.item_id)
    events, rejected, tasks = [], [], []
    usage = LLMUsage(model=llm.model)
    warnings = []
    for doc in sorted(documents, key=lambda d: (d.received_at, d.doc_id)):
        key = doc.thread_id or doc.doc_id
        doc_thread[doc.doc_id] = key
        items = thread_items.setdefault(key, [])
        pp = prepass.run(doc.text, doc.received_at, with_dates=False)
        stmts: list[LLMStatement] = []
        try:
            for part in _chunks(doc):
                batch, u = llm.extract(part, summary, pp)
                stmts += batch.statements
                usage = usage.model_copy(update={
                    "input_tokens": usage.input_tokens + u.input_tokens,
                    "output_tokens": usage.output_tokens + u.output_tokens,
                    "est_cost_usd": usage.est_cost_usd + u.est_cost_usd, "model": u.model})
        except Exception as exc:  # API error after SDK retries, refusal, or malformed output
            reason = "REFUSAL" if isinstance(exc, LLMRefusal) else "EXTRACTION_FAILED"
            rejected.append(RejectedExtraction(doc_id=doc.doc_id, reason=reason, detail=str(exc)[:300]))
            tasks.append(_task("EXTRACTION_FAILED", f"extraction failed for {doc.doc_id}: {type(exc).__name__}",
                               [doc.doc_id], doc.received_at))
            warnings.append(f"{doc.doc_id}: {reason}")
            continue
        # de-duplicate identical statements (chunk overlap)
        seen, uniq = set(), []
        for s in stmts:
            k = (s.quote.strip(), s.stage)
            if k not in seen:
                seen.add(k)
                uniq.append(s)
        ev, rj, tk = statements_to_events(doc, uniq, registry, llm.model, items)
        events += ev
        rejected += rj
        tasks += tk
    events = flag_conflicts(events)
    for ev in events:
        if "CONFLICT" in ev.flags:
            tasks.append(_task("CONFLICT", f"conflicting dates for {ev.item_id} {ev.stage.value}",
                               [ev.doc_id, ev.event_id], ev.stated_at.isoformat() + "T00:00:00"))
        elif ev.confidence.score < th.extractor and not {"AMBIGUOUS_LINK", "AMBIGUOUS_DATE"} & set(ev.flags):
            tasks.append(_task("LOW_CONFIDENCE", f"event confidence {ev.confidence.score:.2f}",
                               [ev.doc_id, ev.event_id], ev.stated_at.isoformat() + "T00:00:00"))
    n_unver = sum(1 for r in rejected if r.reason == "REJECTED_UNVERIFIED_QUOTE")
    mean_conf = sum(e.confidence.score for e in events) / len(events) if events else 1.0
    n_fail = sum(1 for r in rejected if r.reason in ("EXTRACTION_FAILED", "REFUSAL"))
    conf = make_confidence({"c_verified": len(events) / max(len(events) + n_unver, 1),
                            "c_events": mean_conf, "c_docs": 1 - n_fail / max(len(documents), 1)},
                           "share of verified quotes · mean event confidence · share of documents extracted")
    res = ExtractionResult(events=events, review_tasks=list({t.task_id: t for t in tasks}.values()),
                           rejected=rejected)
    provs = [p for e in events for p in e.provenance[:1]] or [
        prov.model(llm.model, "extraction", note=f"{len(documents)} documents, no events")]
    as_of = max((d.received_at.date() for d in documents), default=date.today())
    reasons = [f"{len(res.review_tasks)} item(s) need review"] if res.review_tasks else []
    return make_envelope(SPECIALIST, "extract_promises", as_of, res, conf, provs, th.extractor,
                         extra_human_reasons=reasons, warnings=warnings, llm_usage=usage,
                         model_version=llm.model)


@audited(SPECIALIST, "link_reference")
def link_reference(text: str, registry: Registry, sender: str | None = None) -> Envelope[LinkResult]:
    lk, ambiguous = link(text, registry, registry.vendor_of_sender(sender))
    conf = make_confidence({"c_link": lk.link_confidence}, "link confidence from the score margin")
    provs = [prov.input_ref("registry", note=f"{len(registry.items)} items")]
    return make_envelope(SPECIALIST, "link_reference", date.today(), lk, conf, provs,
                         get_settings().thresholds.extractor,
                         extra_human_reasons=["ambiguous reference"] if ambiguous else [])
