"""The live project: items, schedule graph, truth realisation and target date (T2.4, MD §9.3 step 1)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

import numpy as np
from scipy import special

from ers.common import dist as D
from ers.common import provenance as prov
from ers.generator.durations import DurationTruth
from ers.generator.history import milestone_dates, random_attrs
from ers.generator.model import (
    CAMPUS_COUNTS,
    CAMPUS_HALL,
    CAMPUS_LETTER,
    DUR_STAGES,
    HALL_COUNTS,
    INSTALL_DAYS,
    NOUN,
    PRICE_RANGE,
    RATING_TEXT,
    TAG_PREFIX,
    VOLTAGE_TEXT,
    WORLD_CATEGORIES,
    OrderSpec,
    VendorT,
)
from ers.generator.vendors import vendors_for
from ers.schema import Activity, Item, Stage, StageRecord
from ers.schema import EquipmentCategory as Cat
from ers.specialists.simulator.copula import correlated_normals

GC_PROV = [prov.input_ref("schedule_export.csv", note="GC baseline schedule (synthetic)")]


@dataclass
class ItemT:
    order: OrderSpec
    tag: str
    hall: str
    description: str
    price: float
    po_id: str | None
    po_line: str | None
    package_id: str
    awarded: bool = True
    durations: dict[Stage, int] = field(default_factory=dict)
    actual: dict[Stage, date] = field(default_factory=dict)
    planned: dict[Stage, date] = field(default_factory=dict)
    roj: date | None = None
    shock: dict | None = None  # planted demo slip: {"at": date, "stage": ..., "days": int, "pre": {stage: date}}


def _lognormal_act(median: float, sigma: float) -> object:
    return D.from_lognormal(float(np.log(max(median, 0.5))), sigma, GC_PROV)


def build_items(truth: DurationTruth, vendors: list[VendorT], as_of: date, halls: list[str],
                rng: np.random.Generator) -> tuple[list[ItemT], dict]:
    """Items grouped in packages (one vendor and PO per hall × category). One package stays unawarded."""
    proc_start = as_of - timedelta(days=int(rng.integers(200, 331)))
    vmap = {v.vendor_id: v for v in vendors}
    # demo story vendor: makes power transformers AND unit-sub transformers
    story_v = next(v for v in vendors if Cat.POWER_TRANSFORMER in v.categories
                   and Cat.UNIT_SUB_TRANSFORMER in v.categories)
    story_fac = story_v.factories[0]
    story_hall = halls[0]

    # scale per-hall ranges so the total lands in 30–60 items whatever the hall count (1 hall = one big hall)
    scale = {1: 1.9, 2: 1.0, 3: 0.75}[len(halls)]
    ranges = {c: (max(1, round(lo * scale)), max(max(1, round(lo * scale)), round(hi * scale)))
              for c, (lo, hi) in HALL_COUNTS.items()}
    ranges[Cat.BUSWAY] = (1, 2 if len(halls) == 1 else 1)
    counts: dict[tuple[str, Cat], int] = {}
    for _attempt in range(200):
        counts = {(h, c): int(rng.integers(lo, hi + 1)) for h in halls for c, (lo, hi) in ranges.items()}
        counts[(CAMPUS_HALL, Cat.POWER_TRANSFORMER)] = int(rng.integers(CAMPUS_COUNTS[0], CAMPUS_COUNTS[1] + 1))
        if 30 <= sum(counts.values()) <= 59:  # +1 for the open N+1 transformer package
            break
    else:
        raise RuntimeError(f"could not size a {len(halls)}-hall project within 30–60 items")

    # the unawarded package (for S6): an N+1 main transformer for the campus substation, still out to bid.
    # Its lead time competes with the energization date, so the award decision genuinely matters.
    award_cat = Cat.POWER_TRANSFORMER
    award_key = ("__open__", award_cat)
    counts[award_key] = 1

    items: list[ItemT] = []
    po_counter = 40100 + int(rng.integers(0, 800))
    lead_offset = {Cat.POWER_TRANSFORMER: (0, 20), Cat.MV_SWITCHGEAR: (0, 60),
                   Cat.UNIT_SUB_TRANSFORMER: (0, 60), Cat.GENERATOR: (10, 70)}
    n_campus_pt = counts[(CAMPUS_HALL, Cat.POWER_TRANSFORMER)]
    for (hall_key, cat), n in sorted(counts.items(), key=lambda kv: (kv[0][0] == "__open__", kv[0][0],
                                                                     WORLD_CATEGORIES.index(kv[0][1]))):
        hall = CAMPUS_HALL if hall_key == "__open__" else hall_key
        letter = CAMPUS_LETTER if hall == CAMPUS_HALL else hall[-1]
        if (hall_key, cat) == (CAMPUS_HALL, Cat.POWER_TRANSFORMER) or (hall_key, cat) == (story_hall,
                                                                                          Cat.UNIT_SUB_TRANSFORMER):
            v, fac = story_v, story_fac
        else:
            vs = vendors_for(vendors, cat)
            v = vs[int(rng.integers(len(vs)))]
            fac = v.factories[int(rng.integers(len(v.factories)))]
        awarded = (hall_key, cat) != award_key
        lo, hi = lead_offset.get(cat, (20, 120))
        order_date = (proc_start + timedelta(days=int(rng.integers(lo, hi + 1)))) if awarded \
            else as_of + timedelta(days=21)
        po_counter += 1
        po_id = f"PO-{po_counter}" if awarded else None
        pkg = f"PKG-{TAG_PREFIX[cat]}-{letter}" + ("2" if not awarded else "")
        custom, volt, rating = random_attrs(cat, rng)  # one spec per package
        if not awarded:
            custom, volt, rating = False, 0, 0  # the N+1 unit is a standard-spec transformer
        first = n_campus_pt if not awarded else 0     # the N+1 unit continues the campus numbering
        for k in range(n):
            tag = f"{TAG_PREFIX[cat]}-{letter}-{first + k + 1:02d}"
            desc = f"{RATING_TEXT[cat][rating]} {VOLTAGE_TEXT[cat][volt]} {NOUN[cat]}"
            if custom:
                desc = "custom " + desc
            lo_p, hi_p = PRICE_RANGE[cat]
            price = float(round(rng.uniform(lo_p, hi_p) * (1.2 if custom else 1.0), -3))
            o = OrderSpec(order_id=tag, project_id="", category=cat, custom_design=custom, voltage_level=volt,
                          rating_bucket=rating, quantity=1, vendor_id=v.vendor_id if awarded else "",
                          factory_id=fac.factory_id if awarded else "", region=fac.region if awarded else "DOMESTIC",
                          order_date=order_date, hall=hall)
            items.append(ItemT(order=o, tag=tag, hall=hall, description=desc, price=price,
                               po_id=po_id, po_line=str(k + 1) if awarded else None, package_id=pkg,
                               awarded=awarded))
    meta = {"proc_start": proc_start, "story_vendor": story_v.vendor_id, "story_factory": story_fac.factory_id,
            "award_package": f"PKG-{TAG_PREFIX[award_cat]}-{CAMPUS_LETTER}2", "award_category": award_cat.value,
            "vmap": vmap}
    return items, meta


def realise_items(items: list[ItemT], truth: DurationTruth, vendors: dict[str, VendorT],
                  rng: np.random.Generator) -> None:
    """True durations/dates for awarded items (one joint draw) and the benchmark-based plan."""
    awarded = [it for it in items if it.awarded]
    durs = truth.sample([it.order for it in awarded], vendors, rng)
    for it in awarded:
        it.durations = durs[it.tag]
        it.actual = milestone_dates(it.order.order_date, it.durations)
    for it in items:
        c = truth.cats[it.order.category]
        plan_d = {Stage.SUBMITTAL_PREP: c.stage_median[Stage.SUBMITTAL_PREP],
                  Stage.SUBMITTAL_REVIEW: c.stage_median[Stage.SUBMITTAL_REVIEW],
                  Stage.FABRICATION: c.fab_median_days, Stage.FAT: c.stage_median[Stage.FAT],
                  Stage.SHIPPING: truth.ship_median["DOMESTIC"]}
        it.planned = milestone_dates(it.order.order_date, {k: int(round(v)) for k, v in plan_d.items()})
        it.roj = it.planned[Stage.ON_SITE] + timedelta(days=int(rng.integers(-14, 22)))


def plant_story(items: list[ItemT], meta: dict, as_of: date, rng: np.random.Generator) -> dict:
    """The demo event: the campus transformer slips, then a second item from the same factory (MD §9.3 step 7)."""
    story = {}
    mtx = next((it for it in items if it.order.category == Cat.POWER_TRANSFORMER and it.awarded), None)
    if mtx is None:
        return story
    t1 = as_of + timedelta(days=int(rng.integers(18, 25)))
    if mtx.actual[Stage.FABRICATION] <= t1:
        return story
    candidates = [it for it in items if it.awarded and it is not mtx and it.order.factory_id == mtx.order.factory_id
                  and it.actual[Stage.FABRICATION] > t1 + timedelta(days=12)]
    for it, at, days in [(mtx, t1, int(rng.integers(35, 57)))] + (
            [(candidates[0], t1 + timedelta(days=int(rng.integers(3, 11))), int(rng.integers(20, 36)))]
            if candidates else []):
        pre = dict(it.actual)
        it.durations[Stage.FABRICATION] += days
        it.actual = milestone_dates(it.order.order_date, it.durations)
        it.shock = {"at": at, "stage": Stage.FABRICATION.value, "days": days, "pre": pre}
        story[it.tag] = {"at": at.isoformat(), "extra_fabrication_days": days,
                         "factory_id": it.order.factory_id}
    return story


def stage_records(it: ItemT, as_of: date) -> list[StageRecord]:
    if not it.awarded:
        return [StageRecord(stage=s, status="NOT_STARTED", planned_finish=it.planned.get(s)) for s in Stage]
    recs = []
    start = it.order.order_date
    for s in Stage:
        if s in (Stage.RELEASE, Stage.ON_SITE):
            fin = it.actual[s]
            done = fin <= as_of
            recs.append(StageRecord(stage=s, status="COMPLETE" if done else "NOT_STARTED",
                                    actual_start=fin if done else None, actual_finish=fin if done else None,
                                    planned_finish=it.planned[s]))
            continue
        fin = it.actual[s]
        if fin <= as_of:
            recs.append(StageRecord(stage=s, status="COMPLETE", actual_start=start, actual_finish=fin,
                                    planned_finish=it.planned[s]))
        elif start <= as_of:
            recs.append(StageRecord(stage=s, status="IN_PROGRESS", actual_start=start, planned_finish=it.planned[s]))
        else:
            recs.append(StageRecord(stage=s, status="NOT_STARTED", planned_finish=it.planned[s]))
        start = fin
    return recs


def to_item(it: ItemT, as_of: date) -> Item:
    o = it.order
    return Item(
        item_id=it.tag, category=o.category, description=it.description,
        attributes={"voltage_class": float(o.voltage_level), "rating_bucket": float(o.rating_bucket),
                    "custom_design": o.custom_design, "quantity": float(o.quantity), "hall": it.hall,
                    "package_id": it.package_id, "price": it.price,
                    # ship-from factory as stated on the PO (unawarded packages have none yet)
                    **({"factory_id": o.factory_id, "ship_region": o.region} if o.vendor_id else {})},
        vendor_id=o.vendor_id or None, po_id=it.po_id, po_line=it.po_line, roj_date=it.roj,
        stages=stage_records(it, as_of), install_activity_id=f"inst_{it.tag}",
    )


def build_activities(items: list[ItemT], halls: list[str], as_of: date, rng: np.random.Generator,
                     utility_median_days: float) -> list[Activity]:
    acts: list[Activity] = []
    all_halls = [*halls, CAMPUS_HALL]
    for h in all_halls:
        acts.append(Activity(activity_id=f"con_{h}", name=f"{h}: electrical rooms ready for equipment",
                             kind="CONSTRUCTION", duration=_lognormal_act(rng.uniform(45, 150), 0.12),
                             earliest_start=as_of, hall=h))
    for it in items:
        acts.append(Activity(activity_id=f"inst_{it.tag}", name=f"Install {it.tag}", kind="INSTALL",
                             duration=_lognormal_act(INSTALL_DAYS[it.order.category], 0.25),
                             predecessors=[f"item:{it.tag}:ON_SITE", f"con_{it.hall}"], item_id=it.tag,
                             hall=it.hall))
    acts.append(Activity(activity_id="ext_utility", name="Utility: permanent power available", kind="EXTERNAL",
                         duration=_lognormal_act(utility_median_days, 0.15), earliest_start=as_of,
                         hall=CAMPUS_HALL))
    campus_inst = [f"inst_{it.tag}" for it in items if it.hall == CAMPUS_HALL]
    acts.append(Activity(activity_id="com_Campus_substation", name="Campus: main substation energized",
                         kind="COMMISSION", duration=_lognormal_act(21, 0.2),
                         predecessors=[*campus_inst, "ext_utility"], hall=CAMPUS_HALL))
    for h in halls:
        inst = [f"inst_{it.tag}" for it in items if it.hall == h]
        steps = [("L2", "Level 2 inspections", 10, inst), ("L3", "Level 3 start-up", 14, None),
                 ("L4", "Level 4 functional tests", 21, None), ("L5", "Level 5 integrated systems test", 14, None)]
        prev = None
        for code, name, med, preds in steps:
            p = preds if preds is not None else [prev]
            if code == "L3":
                p = [prev, "com_Campus_substation"]
            aid = f"com_{h}_{code}"
            acts.append(Activity(activity_id=aid, name=f"{h}: {name}", kind="COMMISSION",
                                 duration=_lognormal_act(med, 0.2), predecessors=p, hall=h))
            prev = aid
    acts.append(Activity(activity_id="ms_energization", name="Energization milestone", kind="MILESTONE",
                         duration=D.point(0.0, GC_PROV), predecessors=[f"com_{h}_L5" for h in halls]))
    return acts


# ---------------------------------------------------------------------------- truth forward pass
def topo_order(acts: list[Activity]) -> list[Activity]:
    by_id = {a.activity_id: a for a in acts}
    seen, out = set(), []

    def visit(a: Activity) -> None:
        if a.activity_id in seen:
            return
        seen.add(a.activity_id)
        for p in a.predecessors:
            if p in by_id:
                visit(by_id[p])
        out.append(a)

    for a in acts:
        visit(a)
    return out


def forward(acts: list[Activity], onsite: dict[str, np.ndarray], act_dur: dict[str, np.ndarray],
            as_of: date) -> dict[str, np.ndarray]:
    """Finish offsets (days after as_of) of every activity. onsite: item tag → arrival offsets."""
    fin: dict[str, np.ndarray] = {}
    for a in topo_order(acts):
        es = 0.0 if a.earliest_start is None else float((a.earliest_start - as_of).days)
        start = np.full_like(act_dur[a.activity_id], es)
        for p in a.predecessors:
            pv = onsite[p.split(":")[1]] if p.startswith("item:") else fin[p]
            start = np.maximum(start, pv)
        fin[a.activity_id] = start + act_dur[a.activity_id]
    return fin


def remaining_onsite_samples(items: list[ItemT], truth: DurationTruth, vendors: dict[str, VendorT],
                             as_of: date, n: int, rng: np.random.Generator) -> dict[str, np.ndarray]:
    """Truth-model distribution (not the realisation) of each item's arrival offset given the state at as_of."""
    nodes, meta = [], []
    for it in items:
        o = it.order
        for s in DUR_STAGES:
            nodes.append(truth.node_factors(o, s) if it.awarded else {})
            meta.append((it, s))
    z = correlated_normals(n, nodes, rng)
    u = special.ndtr(z)
    out = {it.tag: np.zeros(n) for it in items}
    for k, (it, s) in enumerate(meta):
        o = it.order
        v = vendors.get(o.vendor_id)
        mu, sig = truth.log_median(o, s, v), truth.sigma(o.category, s)
        dist = D.Dist("lognormal", {"mu": mu, "sigma": sig})
        if not it.awarded:
            out[it.tag] += dist.ppf(u[:, k])
            continue
        start = it.order.order_date if s == DUR_STAGES[0] else it.actual[DUR_STAGES[DUR_STAGES.index(s) - 1]]
        finish = it.actual[s]
        if finish <= as_of:
            continue
        if start <= as_of:
            out[it.tag] += dist.truncate_below(float((as_of - start).days)).ppf(u[:, k])
        else:
            out[it.tag] += dist.ppf(u[:, k])
    for it in items:
        if not it.awarded:
            out[it.tag] += float((it.order.order_date - as_of).days)
    return out


def activity_samples(acts: list[Activity], n: int, rng: np.random.Generator) -> dict[str, np.ndarray]:
    return {a.activity_id: D.Dist.of(a.duration).sample(n, rng) for a in acts}


def choose_target(items: list[ItemT], acts: list[Activity], truth: DurationTruth, vendors: dict[str, VendorT],
                  as_of: date, rng: np.random.Generator, n: int = 3000) -> tuple[date, float, np.ndarray]:
    onsite = remaining_onsite_samples(items, truth, vendors, as_of, n, rng)
    fin = forward(acts, onsite, activity_samples(acts, n, rng), as_of)
    te = fin["ms_energization"]
    p_target = float(rng.uniform(0.35, 0.70))
    d = as_of + timedelta(days=int(np.ceil(np.quantile(te, p_target))))
    d = d + timedelta(days=(4 - d.weekday()) % 7)  # round up to a Friday
    return d, p_target, te


def expected_onsite_offset(it: ItemT, truth: DurationTruth, vendors: dict[str, VendorT], as_of: date) -> float:
    if it.awarded:
        return float((it.actual[Stage.ON_SITE] - as_of).days)
    return float((it.order.order_date - as_of).days) + sum(
        np.exp(truth.log_median(it.order, s, None)) for s in DUR_STAGES)
