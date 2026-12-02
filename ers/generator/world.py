"""Generate a full synthetic project world from a seed (T2.11, MD §9.2).

The same seed gives byte-identical output. Visible files feed the engine; `_truth/` is read only by evals.
"""

from __future__ import annotations

import hashlib
import shutil
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from ers.common.config import get_settings
from ers.common.io import write_csv, write_json, write_jsonl
from ers.common.rng import child_rng
from ers.generator import catalog as catalog_mod
from ers.generator.documents import Msg, Renderer, Stmt, build_messages, count_templates, load_templates
from ers.generator.durations import BENCHMARK_PATH, DurationTruth, load_benchmarks
from ers.generator.events import build_stream
from ers.generator.history import ORDER_COLUMNS, PROMISE_COLUMNS, make_history
from ers.generator.model import DUR_STAGES, GENERATOR_VERSION, PROMISE_STAGES, PromiseT
from ers.generator.promises import promise_sequence
from ers.generator.schedule import (
    activity_samples,
    build_activities,
    build_items,
    choose_target,
    forward,
    plant_story,
    realise_items,
    to_item,
)
from ers.generator.vendors import make_vendors
from ers.schema import EquipmentCategory as Cat
from ers.schema import Project, Stage, Vendor

DEFAULT_AS_OF = date(2026, 12, 1)
DOC_WINDOW_DAYS = 42


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def generate_world(seed: int, out_root: str | Path = "data/generated", as_of: date = DEFAULT_AS_OF,
                   horizon_weeks: int | None = None) -> Path:
    project_id = f"proj_{seed}"
    out = Path(out_root) / project_id
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    bench = load_benchmarks()
    settings = get_settings()

    vendors = make_vendors(child_rng(seed, "vendors"))
    vmap = {v.vendor_id: v for v in vendors}
    truth = DurationTruth(child_rng(seed, "durations"), bench, settings.copula.loadings)
    hist_orders, hist_promises = make_history(truth, vendors, as_of, child_rng(seed, "history"))

    rng = child_rng(seed, "project")
    n_halls = int(rng.integers(1, 4))
    halls = [f"Hall-{c}" for c in "ABC"[:n_halls]]
    items, meta = build_items(truth, vendors, as_of, halls, rng)
    realise_items(items, truth, vmap, child_rng(seed, "realise"))

    mtx = [it for it in items if it.order.category == Cat.POWER_TRANSFORMER]
    mtx_plan = max((it.planned[Stage.ON_SITE] - as_of).days for it in mtx)
    utility_median = float(max(60, mtx_plan - rng.uniform(0, 60)))
    acts = build_activities(items, halls, as_of, rng, utility_median)

    target, p_target, _te = choose_target(items, acts, truth, vmap, as_of, child_rng(seed, "target"))
    story = plant_story(items, meta, as_of, child_rng(seed, "story"))

    c = float(round(rng.uniform(150e3, 400e3), -4))
    budget = float(round(c * rng.uniform(15, 30), -5))
    name = f"Synthetic Campus {seed} (synthetic)"
    project = Project(project_id=project_id, name=name, as_of=as_of, target_energization=target,
                      delay_cost_per_day=c, recovery_budget=budget, halls=halls,
                      energization_scope="Phase 1: all halls on permanent power with Level 5 IST complete")

    # --- catalog and bids (needs realised items) -------------------------------------------------
    cat_rng = child_rng(seed, "catalog")
    actions, bids, cat_docs, cat_truth = catalog_mod.make_catalog(items, vendors, truth, as_of, halls, name, cat_rng)

    # --- truth realisation of the schedule and of energization (no actions) -----------------------
    act_rng = child_rng(seed, "activities")
    act_real = {k: float(v[0]) for k, v in activity_samples(acts, 1, act_rng).items()}
    cheapest = min(bids, key=lambda b: b.price) if bids else None
    onsite = {}
    for it in items:
        if it.awarded:
            onsite[it.tag] = np.array([float((it.actual[Stage.ON_SITE] - as_of).days)])
        else:
            bt = cat_truth["bids"][cheapest.bid_id]
            onsite[it.tag] = np.array([float((date.fromisoformat(bt["on_site"]) - as_of).days)])
    fin = forward(acts, onsite, {k: np.array([v]) for k, v in act_real.items()}, as_of)
    te_true = as_of + timedelta(days=int(np.ceil(fin["ms_energization"][0])))

    # --- live-project promises, statuses and documents -------------------------------------------
    horizon_weeks = horizon_weeks or int(rng.integers(8, 13))
    horizon_end = as_of + timedelta(weeks=horizon_weeks)
    window_start = as_of - timedelta(days=DOC_WINDOW_DAYS)
    p_rng = child_rng(seed, "promises")
    live: list[PromiseT] = []
    resolved_rows: list[dict] = []
    for it in items:
        if not it.awarded:
            continue
        v = vmap[it.order.vendor_id]
        for st in PROMISE_STAGES:
            bb, forced = None, None
            if it.shock and st in (Stage.FAT, Stage.ON_SITE):
                bb = (it.shock["at"], it.shock["pre"][st])
                forced = [it.shock["at"]]
            seq = promise_sequence(it.tag, v, st, it.order.order_date, it.actual[st], p_rng, until=horizon_end,
                                   project_id=project_id, belief_before=bb, forced_times=forced)
            for p in seq:
                if p.stated_at < window_start:
                    if it.actual[st] <= as_of:  # resolved before now: part of the visible history
                        resolved_rows.append({"project_id": project_id, "item_id": it.tag, "vendor_id": v.vendor_id,
                                              "stage": st.value, "stated_at": p.stated_at.isoformat(),
                                              "promised_date": p.promised_date.isoformat(),
                                              "actual_date": p.actual_date.isoformat()})
                    continue
                live.append(p)
    item_by = {it.tag: it for it in items}
    stmts: list[Stmt] = [Stmt(kind="PROMISE", item=item_by[p.item_id], stage=p.stage, date=p.promised_date,
                              promise=p) for p in live]
    s_rng = child_rng(seed, "status")
    for it in items:
        if not it.awarded:
            continue
        for st in PROMISE_STAGES:
            fin_d = it.actual[st]
            if window_start <= fin_d <= horizon_end and s_rng.random() < 0.7:
                stmts.append(Stmt(kind="STATUS", item=it, stage=st, date=fin_d))
    d_rng = child_rng(seed, "documents")
    n_chatter = max(2, len(stmts) // 30)
    msgs: list[Msg] = build_messages(stmts, vmap, items, d_rng, (window_start, horizon_end), as_of, n_chatter)
    renderer = Renderer(name, d_rng, load_templates())
    visible_docs, future_docs, labels = [], [], []
    for k, m in enumerate(msgs):
        doc_id = f"doc_{k + 1:04d}"
        folder = "events/docs" if m.future else "documents"
        doc, labs = renderer.render_msg(m, doc_id, f"{folder}/{doc_id}.txt")
        (out / folder).mkdir(parents=True, exist_ok=True)
        (out / folder / f"{doc_id}.txt").write_text(doc.text, encoding="utf-8", newline="\n")
        (future_docs if m.future else visible_docs).append(doc)
        labels.append({"doc_id": doc_id, "future": m.future, "kind": m.kind, "labels": labs})
    for d in cat_docs:
        (out / "catalog" / "docs").mkdir(parents=True, exist_ok=True)
        (out / "catalog" / "docs" / f"{d.doc_id}.txt").write_text(d.text, encoding="utf-8", newline="\n")

    stream = build_stream(items, future_docs, as_of, horizon_end, child_rng(seed, "events"))

    # --- write visible files ---------------------------------------------------------------------
    write_json(out / "project.json", project)
    write_json(out / "vendors.json", [Vendor(vendor_id=v.vendor_id, display_name=v.display_name,
                                             categories=v.categories, factories=[f.factory_id for f in v.factories])
                                      for v in vendors])
    write_json(out / "factories.json", [{"factory_id": f.factory_id, "vendor_id": v.vendor_id, "region": f.region}
                                        for v in vendors for f in v.factories])
    write_json(out / "items.json", [to_item(it, as_of) for it in items])
    write_json(out / "activities.json", acts)
    write_csv(out / "pos.csv", [{"po_id": it.po_id, "line": it.po_line, "item_id": it.tag,
                                 "vendor_id": it.order.vendor_id, "order_date": it.order.order_date.isoformat(),
                                 "price": it.price} for it in items if it.awarded])
    write_csv(out / "history" / "orders.csv", hist_orders, ORDER_COLUMNS)
    all_promises = hist_promises + sorted(resolved_rows, key=lambda r: (r["stated_at"], r["item_id"], r["stage"]))
    write_csv(out / "history" / "promises.csv", all_promises, PROMISE_COLUMNS)
    write_jsonl(out / "documents" / "documents.jsonl", visible_docs)
    write_jsonl(out / "events" / "documents.jsonl", future_docs)
    write_jsonl(out / "events" / "stream.jsonl", stream)
    write_json(out / "catalog" / "actions.json", actions)
    write_json(out / "catalog" / "bids.json", {"package_id": cat_truth.get("package", {}).get("package_id"),
                                               "items": cat_truth.get("package", {}).get("items", []),
                                               "award_date": cat_truth.get("package", {}).get("award_date"),
                                               "bids": [b.model_dump(mode="json") for b in bids]})
    write_jsonl(out / "catalog" / "documents.jsonl", cat_docs)

    # --- hidden truth ----------------------------------------------------------------------------
    t = out / "_truth"
    write_json(t / "vendors.json", [{"vendor_id": v.vendor_id, "bias": v.bias, "sigma": v.sigma,
                                     "late_revealing": v.late_revealing, "archetype": v.archetype,
                                     "manufacturer_effect": v.manuf_effect, "history_weight": v.history_weight}
                                    for v in vendors])
    write_json(t / "durations.json", truth.summary())
    write_json(t / "items.json", {it.tag: {
        "awarded": it.awarded, "vendor_id": it.order.vendor_id or None, "factory_id": it.order.factory_id or None,
        "region": it.order.region, "order_date": it.order.order_date.isoformat(),
        "durations": {s.value: it.durations[s] for s in DUR_STAGES} if it.awarded else None,
        "actual": {s.value: d.isoformat() for s, d in it.actual.items()} if it.awarded else None,
        "shock": ({k: (v.isoformat() if isinstance(v, date) else v) for k, v in it.shock.items() if k != "pre"}
                  if it.shock else None)} for it in items})
    write_json(t / "activities.json", act_real)
    write_json(t / "energization.json", {"target": target.isoformat(), "p_target_baseline": p_target,
                                         "actual_no_action": te_true.isoformat(),
                                         "on_time_no_action": te_true <= target,
                                         "baseline_award_bid": cheapest.bid_id if cheapest else None})
    write_jsonl(t / "doc_labels.jsonl", labels)
    write_csv(t / "live_promises.csv", [{
        "item_id": p.item_id, "vendor_id": p.vendor_id, "stage": p.stage.value, "kind": p.kind,
        "stated_at": p.stated_at.isoformat(), "promised_date": p.promised_date.isoformat(),
        "actual_date": p.actual_date.isoformat()} for p in sorted(live, key=lambda p: (p.stated_at, p.item_id))])
    write_json(t / "catalog.json", cat_truth)
    write_json(t / "story.json", story)

    templates = load_templates()
    write_json(out / "manifest.json", {
        "project_id": project_id, "seed": seed, "generator_version": GENERATOR_VERSION, "as_of": as_of.isoformat(),
        "horizon_end": horizon_end.isoformat(), "doc_window_start": window_start.isoformat(),
        "benchmarks_sha256": _sha(BENCHMARK_PATH), "n_templates": count_templates(templates),
        "assumptions": {"delay_cost_per_day": "drawn U(150k, 400k) USD/day, demo assumption",
                        "recovery_budget": "c × U(15, 30) days, demo assumption",
                        "prices": "category ranges in ers/generator/model.py, assumption"},
        "counts": {"vendors": len(vendors), "halls": len(halls), "items": len(items), "activities": len(acts),
                   "history_orders": len(hist_orders), "history_promises": len(all_promises),
                   "documents_visible": len(visible_docs), "documents_future": len(future_docs),
                   "events": len(stream), "actions": len(actions), "bids": len(bids),
                   "labels": sum(len(x["labels"]) for x in labels)},
        "hidden": ["_truth/"],
    })
    return out
