"""Recovery-action offers and bids, each with a source document (T2.9, MD §9.3 step 8)."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import numpy as np

from ers.common import provenance as prov
from ers.common.templates import format_money
from ers.generator.durations import DurationTruth
from ers.generator.history import milestone_dates
from ers.generator.model import DUR_STAGES, FOOTER, SYNTH, OrderSpec, VendorT
from ers.generator.promises import solve_horizon
from ers.generator.vendors import vendors_for
from ers.schema import Action, Bid, Document, Stage
from ers.schema import EquipmentCategory as Cat
from ers.specialists.simulator.copula import correlated_normals

GC_NAME = f"GC Project Controls {SYNTH}"
GC_EMAIL = "controls@gc-builder.example"
AIR_OK = {Cat.MV_SWITCHGEAR, Cat.LV_SWITCHBOARD, Cat.UPS, Cat.BUSWAY}


class OfferDocs:
    def __init__(self, project: str) -> None:
        self.project = project
        self.docs: list[Document] = []

    def add(self, sender_name: str, sender_email: str, subject: str, sentence: str, day: date,
            extra: str = "") -> tuple[str, str]:
        doc_id = f"doc_cat_{len(self.docs) + 1:03d}"
        text = (f"From: {sender_name} <{sender_email}>\nDate: {day.isoformat()}\nSubject: {subject}\n\n"
                f"Hello,\n\n{sentence}{(' ' + extra) if extra else ''}\n\nRegards,\n{sender_name}\n\n{FOOTER}\n")
        self.docs.append(Document(doc_id=doc_id, kind="EMAIL", received_at=datetime(day.year, day.month, day.day, 10),
                                  sender=sender_email, subject=subject, text=text,
                                  source_path=f"catalog/docs/{doc_id}.txt"))
        assert sentence in text
        return doc_id, sentence


def make_catalog(items, vendors: list[VendorT], truth: DurationTruth, as_of: date, halls: list[str],
                 project_name: str, rng: np.random.Generator) -> tuple[list[Action], list[Bid], list[Document], dict]:
    vmap = {v.vendor_id: v for v in vendors}
    od = OfferDocs(project_name)
    actions: list[Action] = []
    truth_out: dict = {"actions": {}, "bids": {}}
    day = as_of - timedelta(days=int(rng.integers(1, 6)))

    def src(doc_id: str, quote: str) -> object:
        return prov.doc(doc_id, quote=quote)

    # EXPEDITE: fabrication still running well past as_of
    fab_open = [it for it in items if it.awarded and it.actual[Stage.FABRICATION] > as_of + timedelta(days=30)]
    rng.shuffle(fab_open)
    # the GC always asks the main-transformer vendor for an expedite quote; other offers are a random subset
    fab_open.sort(key=lambda x: x.order.category != Cat.POWER_TRANSFORMER)
    for it in sorted(fab_open[:8], key=lambda x: x.tag):
        v = vmap[it.order.vendor_id]
        fab_med = float(np.exp(truth.log_median(it.order, Stage.FABRICATION, v)))
        days = int(np.clip(round(rng.uniform(0.12, 0.25) * fab_med), 10, 60))
        p = float(round(rng.uniform(0.55, 0.9), 2))
        cost = float(round(rng.uniform(0.02, 0.06) * it.price, -3))
        sent = (f"We can expedite fabrication of {it.tag} to recover approximately {days} days for an additional "
                f"{format_money(cost)}; based on current shop loading we estimate a {int(p * 100)}% chance of "
                f"achieving the full recovery.")
        did, q = od.add(f"Sales Rep {v.letter}1 {SYNTH}", f"sales@{v.domain}", f"Expedite option for {it.tag}",
                        sent, day)
        aid = f"act_exp_{it.tag}"
        actions.append(Action(action_id=aid, kind="EXPEDITE", item_id=it.tag, stage=Stage.FABRICATION, cost=cost,
                              effect={"stage": "FABRICATION", "days_saved": days, "p_success": p,
                                      "min_fraction": 0.5},
                              reversible=True, source=src(did, q), exclusive_group=f"{it.tag}:FABRICATION",
                              description=f"Expedite fabrication of {it.tag}"))
        truth_out["actions"][aid] = {"success": bool(rng.random() < p), "days_saved": days}

    # AIR_FREIGHT: overseas, not yet shipped, air-transportable categories
    air = [it for it in items if it.awarded and it.order.region != "DOMESTIC" and it.order.category in AIR_OK
           and it.actual[Stage.FAT] > as_of]
    rng.shuffle(air)
    for it in sorted(air[:5], key=lambda x: x.tag):
        d_air = int(rng.integers(3, 7))
        cost = float(round(rng.uniform(60e3, 220e3), -3))
        sent = (f"Air freight for {it.tag} from the factory to site would take about {d_air} days door to door "
                f"at a cost of {format_money(cost)}.")
        did, q = od.add(f"Freight Desk {SYNTH}", "quotes@air-freight.example", f"Air freight quote {it.tag}", sent,
                        day)
        aid = f"act_air_{it.tag}"
        actions.append(Action(action_id=aid, kind="AIR_FREIGHT", item_id=it.tag, stage=Stage.SHIPPING, cost=cost,
                              effect={"shipping_days": d_air}, reversible=True, source=src(did, q),
                              exclusive_group=f"{it.tag}:SHIPPING", description=f"Air-freight {it.tag}"))
        truth_out["actions"][aid] = {"shipping_days": d_air}

    # ALT_SOURCE: fabrication not started (or barely), another vendor makes the category
    alt_c = [it for it in items if it.awarded and it.actual[Stage.SUBMITTAL_REVIEW] > as_of - timedelta(days=20)
             and len(vendors_for(vendors, it.order.category)) > 1]
    rng.shuffle(alt_c)
    for it in sorted(alt_c[:2], key=lambda x: x.tag):
        alts = [v for v in vendors_for(vendors, it.order.category) if v.vendor_id != it.order.vendor_id]
        av = alts[int(rng.integers(len(alts)))]
        fac = av.factories[0]
        o = OrderSpec(order_id=f"alt_{it.tag}", project_id="", category=it.order.category,
                      custom_design=it.order.custom_design, voltage_level=it.order.voltage_level,
                      rating_bucket=it.order.rating_bucket, quantity=1, vendor_id=av.vendor_id,
                      factory_id=fac.factory_id, region=fac.region, order_date=as_of + timedelta(days=7))
        d = truth.sample([o], vmap, rng)[o.order_id]
        total = sum(d.values()) + 7
        quoted = int(round(solve_horizon(total, av.bias, av.sigma, float(rng.standard_normal()))))
        cancel = float(round(rng.uniform(0.05, 0.15) * it.price, -3))
        delta = float(round(max(0.0, rng.uniform(-0.05, 0.15) * it.price), -3))
        sent = (f"{av.display_name} can supply an equivalent unit for {it.tag} with delivery {quoted} days after "
                f"order, at {format_money(delta)} above the current price.")
        did, q = od.add(f"Sales Rep {av.letter}1 {SYNTH}", f"sales@{av.domain}", f"Alternate source for {it.tag}",
                        sent, day, extra=f"The cancellation fee with the current vendor is {format_money(cancel)}.")
        aid = f"act_alt_{it.tag}"
        actions.append(Action(action_id=aid, kind="ALT_SOURCE", item_id=it.tag, stage=Stage.FABRICATION,
                              cost=cancel + delta,
                              effect={"alt_vendor_id": av.vendor_id, "alt_factory_id": fac.factory_id,
                                      "alt_region": fac.region, "quoted_lead_time_days": quoted, "order_delay_days": 7,
                                      "cancel_fee": cancel, "price_delta": delta},
                              reversible=False, source=src(did, q), exclusive_group=f"{it.tag}:FABRICATION",
                              description=f"Re-source {it.tag} from {av.display_name}"))
        truth_out["actions"][aid] = {"durations": {s.value: d[s] for s in DUR_STAGES},
                                     "on_site_offset_days": total}

    # RESEQUENCE: install busway in parallel with Level 3 (GC proposal)
    for h in halls:
        bw = [it for it in items if it.hall == h and it.order.category == Cat.BUSWAY]
        if not bw:
            continue
        cost = float(round(rng.uniform(15e3, 60e3), -3))
        tags = ", ".join(b.tag for b in bw)
        sent = (f"We can resequence {h} so that busway {tags} is installed in parallel with Level 3 start-up "
                f"instead of before Level 2, for an added cost of {format_money(cost)}.")
        did, q = od.add(GC_NAME, GC_EMAIL, f"{h} resequencing option", sent, day)
        changes = []
        for b in bw:
            changes.append({"activity": f"com_{h}_L2", "remove_pred": f"inst_{b.tag}"})
            changes.append({"activity": f"com_{h}_L4", "add_pred": f"inst_{b.tag}"})
        actions.append(Action(action_id=f"act_reseq_{h}", kind="RESEQUENCE", item_id=None, stage=None, cost=cost,
                              effect={"edge_changes": changes}, reversible=True, source=src(did, q),
                              exclusive_group=f"{h}:RESEQUENCE", description=f"Resequence busway in {h}"))

    # TEMP_POWER: rented generation lets every hall run L3/L4 before the campus substation is energized
    # (energization needs all halls, so a partial offer could never pay off)
    daily = float(round(rng.uniform(12e3, 25e3) * len(halls), -3))
    mob = float(round(rng.uniform(50e3, 150e3) * len(halls), -3))
    sent = (f"Temporary generator power for start-up of {', '.join(halls)} can be mobilized for {format_money(mob)} "
            f"plus {format_money(daily)} per day, for up to 60 days.")
    did, q = od.add(f"Temp Power Rentals {SYNTH}", "rentals@temp-power.example", "Temporary power for commissioning",
                    sent, day)
    actions.append(Action(action_id="act_temp_campus", kind="TEMP_POWER", item_id=None, stage=None, cost=mob,
                          effect={"bypass_node": "com_Campus_substation",
                                  "activities": [f"com_{h}_L3" for h in halls],
                                  "reattach": [f"com_{h}_L5" for h in halls], "daily_cost": daily, "max_days": 60},
                          reversible=True, source=src(did, q), exclusive_group="campus:TEMP_POWER",
                          description="Temporary power for commissioning of all halls"))

    # BIDS for the unawarded package
    pkg_items = [it for it in items if not it.awarded]
    bids: list[Bid] = []
    if pkg_items:
        cat = pkg_items[0].order.category
        cand = vendors_for(vendors, cat)
        base_price = sum(it.price for it in pkg_items)
        award_day = pkg_items[0].order.order_date
        orders = []
        for v in cand:
            fac = v.factories[0]
            orders.append(OrderSpec(order_id=f"bid_{v.vendor_id}", project_id="", category=cat,
                                    custom_design=pkg_items[0].order.custom_design,
                                    voltage_level=pkg_items[0].order.voltage_level,
                                    rating_bucket=pkg_items[0].order.rating_bucket, quantity=1, vendor_id=v.vendor_id,
                                    factory_id=fac.factory_id, region=fac.region, order_date=award_day))
        # common shocks across bids: one latent draw per stage, shared
        z = correlated_normals(1, [{} for _ in DUR_STAGES], rng)[0]
        for v, o in zip(cand, orders, strict=True):
            d = truth.sample([o], vmap, rng, z_override=z)[o.order_id]
            total = sum(d.values())
            quoted = int(round(solve_horizon(total, v.bias, v.sigma, float(rng.standard_normal()))))
            price = float(round(base_price * (rng.uniform(0.9, 1.1) - 0.4 * (v.bias - 0.10)), -3))
            sent = (f"Our price for the {len(pkg_items)}-unit {pkg_items[0].package_id} package is "
                    f"{format_money(price)}, with delivery {quoted} days after receipt of order.")
            did, q = od.add(f"Sales Rep {v.letter}1 {SYNTH}", f"sales@{v.domain}", f"Bid: {pkg_items[0].package_id}",
                            sent, day)
            bid_id = f"bid_{pkg_items[0].package_id}_{v.vendor_id}"
            bids.append(Bid(bid_id=bid_id, vendor_id=v.vendor_id, price=price, quoted_lead_time_days=float(quoted),
                            quoted_at=day, validity=as_of + timedelta(days=45), source=src(did, q)))
            truth_out["bids"][bid_id] = {"vendor_id": v.vendor_id, "durations": {s.value: d[s] for s in DUR_STAGES},
                                         "total_days": total, "on_site": milestone_dates(award_day, d)[
                                             Stage.ON_SITE].isoformat(), "factory_id": fac.factory_id,
                                         "region": fac.region}
        truth_out["package"] = {"package_id": pkg_items[0].package_id, "items": [it.tag for it in pkg_items],
                                "award_date": award_day.isoformat(), "category": cat.value}
    return actions, bids, od.docs, truth_out
