"""Time-ordered future events for the replayer (T2.10, MD §9.3 step 7)."""

from __future__ import annotations

from datetime import date, datetime, time

import numpy as np

from ers.generator.model import PROMISE_STAGES
from ers.schema import Document, Stage


def build_stream(items, future_docs: list[Document], as_of: date, horizon_end: date,
                 rng: np.random.Generator) -> list[dict]:
    ev: list[dict] = []
    for d in future_docs:
        ev.append({"ts": d.received_at.isoformat(), "kind": "DOC_ARRIVED",
                   "payload": {"doc_id": d.doc_id, "path": d.source_path}})
    for it in items:
        if not it.awarded:
            continue
        for s in Stage:
            fin = it.actual.get(s)
            if fin is None or not (as_of < fin <= horizon_end):
                continue
            ev.append({"ts": datetime.combine(fin, time(18, 0)).isoformat(), "kind": "STAGE_COMPLETED",
                       "payload": {"item_id": it.tag, "stage": s.value, "actual_finish": fin.isoformat(),
                                   "vendor_id": it.order.vendor_id}})
    # one simulated extractor outage on one arriving document
    doc_events = [e for e in ev if e["kind"] == "DOC_ARRIVED"]
    if doc_events:
        victim = doc_events[int(rng.integers(len(doc_events)))]
        ev.append({"ts": victim["ts"], "kind": "TOOL_FAILURE",
                   "payload": {"tool": "extractor", "doc_id": victim["payload"]["doc_id"],
                               "note": "simulated LLM API outage for this document; retry on next event"}})
    # one expected update that never arrives
    open_items = [it for it in items if it.awarded and it.actual[Stage.ON_SITE] > horizon_end]
    if open_items:
        it = open_items[int(rng.integers(len(open_items)))]
        exp = as_of + (horizon_end - as_of) / 2
        ev.append({"ts": datetime.combine(exp, time(12, 0)).isoformat(), "kind": "DOC_MISSING",
                   "payload": {"vendor_id": it.order.vendor_id, "item_id": it.tag,
                               "stage": PROMISE_STAGES[-1].value, "expected_by": exp.isoformat(),
                               "note": "weekly delivery update not received"}})
    order = {"TOOL_FAILURE": 0, "DOC_ARRIVED": 1, "STAGE_COMPLETED": 2, "DOC_MISSING": 3}
    ev.sort(key=lambda e: (e["ts"], order[e["kind"]], str(e["payload"])))
    for k, e in enumerate(ev):
        e["event_id"] = f"evt_{k + 1:05d}"
    return [{"event_id": e["event_id"], "ts": e["ts"], "kind": e["kind"], "payload": e["payload"]} for e in ev]
