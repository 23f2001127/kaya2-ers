"""E6 Extraction: is S1 accurate and honest? (MD §10)

Every generated document (visible and future) carries hidden labels: the commitments it states (item, stage,
promised date, date resolution type, quote). S1 runs with the default free backend available here (the rule
extractor; a local Ollama model is used instead when one is running) and its accepted events are matched to labels
by quote span overlap within the same document.

Metrics: precision, recall, link accuracy (right item), date accuracy by resolution type, stage accuracy,
unverified-quote rate among accepted events (must be 0), review-task rate.

Caveat (stated in the report): documents are rendered from templates, and the rule extractor is tuned to that
phrasing, so these numbers are an upper bound for free-form text, not evidence about it.

Pass bar: P ≥ 0.9, R ≥ 0.85, link ≥ 0.9, unverified = 0.
"""

from __future__ import annotations

from collections import defaultdict

import numpy as np

from ers.eval.common import (
    DEFAULT_SEEDS,
    md_table,
    ok_results,
    parse_seeds,
    run_seeds,
    truth,
    verdict,
    world,
    write_report,
)

NAME = "e6"


def _overlap(a: tuple[int, int], b: tuple[int, int]) -> int:
    return max(0, min(a[1], b[1]) - max(a[0], b[0]))


def per_seed(seed: int) -> dict:
    from ers.common.io import read_json, read_jsonl
    from ers.schema import Document, Item, Vendor
    from ers.specialists.extractor import service as S1
    from ers.specialists.extractor.local import get_llm
    from ers.specialists.extractor.registry import Registry
    w = world(seed)
    t = truth(w)
    docs = [Document.model_validate(d) for d in read_jsonl(w / "documents" / "documents.jsonl")]
    docs += [Document.model_validate(d) for d in read_jsonl(w / "events" / "documents.jsonl")]
    docs.sort(key=lambda d: (d.received_at, d.doc_id))
    items = [Item.model_validate(i) for i in read_json(w / "items.json")]
    vendors = [Vendor.model_validate(v) for v in read_json(w / "vendors.json")]
    llm = get_llm()
    env = S1.extract_promises(docs, Registry(items, vendors), [], llm=llm)
    res = env.result
    text = {d.doc_id: d.text for d in docs}
    labels = {x["doc_id"]: x["labels"] for x in t.labels}
    by_doc = defaultdict(list)
    for e in res.events:
        by_doc[e.doc_id].append(e)
    matched, rows, unverified = 0, [], 0
    n_labels = sum(len(v) for v in labels.values())
    for e in res.events:
        a, b = e.quote_span
        if text[e.doc_id][a:b] != e.raw_quote:
            unverified += 1
    for doc_id, labs in labels.items():
        evs = list(by_doc.get(doc_id, []))
        for lab in labs:
            pos = text.get(doc_id, "").find(lab["quote"])
            if pos < 0:
                continue
            span = (pos, pos + len(lab["quote"]))
            best = max(evs, key=lambda e: _overlap(span, tuple(e.quote_span)), default=None)
            if best is None or _overlap(span, tuple(best.quote_span)) == 0:
                rows.append({"matched": False, "resolution": lab["date_resolution"], "event_type": lab["event_type"]})
                continue
            evs.remove(best)
            matched += 1
            rows.append({"matched": True, "resolution": lab["date_resolution"], "event_type": lab["event_type"],
                         "link_ok": best.item_id == lab["item_id"], "stage_ok": best.stage.value == lab["stage"],
                         "type_ok": best.event_type == lab["event_type"],
                         "date_ok": (best.promised_date.isoformat() if best.promised_date else None)
                         == lab.get("promised_date")})
    return {"seed": seed, "n_docs": len(docs), "n_labels": n_labels, "n_events": len(res.events),
            "matched": matched, "unverified_accepted": unverified,
            "rejected": {r: sum(1 for x in res.rejected if x.reason == r) for r in {x.reason for x in res.rejected}},
            "review_tasks": len(res.review_tasks), "rows": rows, "backend": getattr(llm, "model", type(llm).__name__),
            "seconds": env.timing_ms / 1000 if env.timing_ms else None}


def aggregate(res: dict[int, dict]) -> dict:
    ok = ok_results(res)
    n_ev = sum(r["n_events"] for r in ok.values())
    n_lab = sum(r["n_labels"] for r in ok.values())
    m = sum(r["matched"] for r in ok.values())
    rows = [x for r in ok.values() for x in r["rows"] if x["matched"]]
    prec = m / n_ev if n_ev else None
    rec = m / n_lab if n_lab else None
    link = float(np.mean([x["link_ok"] for x in rows])) if rows else None
    unv = sum(r["unverified_accepted"] for r in ok.values())
    by_res = {}
    for k in sorted({x["resolution"] for x in rows}):
        sel = [x for x in rows if x["resolution"] == k]
        by_res[k] = {"n": len(sel), "date_accuracy": float(np.mean([x["date_ok"] for x in sel]))}
    all_rows = [x for r in ok.values() for x in r["rows"]]
    recall_by_type = {k: float(np.mean([x["matched"] for x in all_rows if x["event_type"] == k]))
                      for k in sorted({x["event_type"] for x in all_rows})}
    rejected = defaultdict(int)
    for r in ok.values():
        for k, v in r["rejected"].items():
            rejected[k] += v
    n_docs = sum(r["n_docs"] for r in ok.values())
    return {"n_seeds": len(ok), "failed_seeds": sorted(set(res) - set(ok)), "n_docs": n_docs, "n_labels": n_lab,
            "n_events": n_ev, "precision": prec, "recall": rec, "link_accuracy": link,
            "stage_accuracy": float(np.mean([x["stage_ok"] for x in rows])) if rows else None,
            "event_type_accuracy": float(np.mean([x["type_ok"] for x in rows])) if rows else None,
            "date_accuracy_by_resolution": by_res, "recall_by_event_type": recall_by_type,
            "unverified_quote_rate": unv / n_ev if n_ev else 0.0, "rejected": dict(rejected),
            "review_tasks_per_doc": sum(r["review_tasks"] for r in ok.values()) / n_docs if n_docs else None,
            "backend": sorted({r["backend"] for r in ok.values()}),
            "pass": (prec is not None and prec >= 0.9 and rec >= 0.85 and link >= 0.9 and unv == 0)}


def run(seeds: str = DEFAULT_SEEDS, workers: int | None = None, force: bool = False) -> dict:
    res = run_seeds(NAME, per_seed, parse_seeds(seeds), workers, force)
    s = aggregate(res)
    md = [f"# E6 Extraction ({s['n_seeds']} worlds, {s['n_docs']:,} documents, {s['n_labels']:,} labelled statements)",
          "", f"Backend: {', '.join(s['backend'])}.", "",
          f"**Pass bar** (P ≥ 0.9, R ≥ 0.85, link ≥ 0.9, unverified = 0): **{verdict(s['pass'])}**", "",
          md_table(["Metric", "Value"], [
              ["Precision", f"{s['precision']:.3f}"], ["Recall", f"{s['recall']:.3f}"],
              ["Link accuracy (matched)", f"{s['link_accuracy']:.3f}"],
              ["Stage accuracy (matched)", f"{s['stage_accuracy']:.3f}"],
              ["Event type accuracy (matched)", f"{s['event_type_accuracy']:.3f}"],
              ["Unverified quotes among accepted events", f"{s['unverified_quote_rate']:.3%}"],
              ["Review tasks per document", f"{s['review_tasks_per_doc']:.3f}"]]), "",
          "Date accuracy by resolution type:", "",
          md_table(["Resolution", "Matched", "Date accuracy"],
                   [[k, v["n"], f"{v['date_accuracy']:.3f}"] for k, v in s["date_accuracy_by_resolution"].items()]),
          "", f"Rejected before use: {s['rejected'] or 'none'}.", "",
          "**Caveat.** The documents are rendered from templates and the rule extractor is tuned to that phrasing, so "
          "these numbers are an upper bound for free-form vendor email, not evidence about it. The local LLM backend "
          "(Ollama) is the path for free text; it was not running for this evaluation."]
    write_report(NAME, s, "\n".join(md))
    return s
