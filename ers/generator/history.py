"""Past completed orders and their promise sequences (T2.6): the training data for S2 and S3."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np

from ers.generator.durations import DurationTruth
from ers.generator.model import DUR_STAGES, MAX_VOLT_LEVEL, WORLD_CATEGORIES, OrderSpec, PromiseT, VendorT
from ers.generator.promises import promise_sequence
from ers.generator.vendors import vendors_for
from ers.schema import Stage

ORDER_COLUMNS = [
    "project_id", "item_id", "category", "custom_design", "voltage_class", "rating_bucket", "quantity",
    "manufacturer_id", "vendor_id", "factory_id", "region", "order_date",
    *[f"{s.value}_days" for s in DUR_STAGES], "on_site_date",
]
PROMISE_COLUMNS = ["project_id", "item_id", "vendor_id", "stage", "stated_at", "promised_date", "actual_date"]


def milestone_dates(order_date: date, d: dict[Stage, int]) -> dict[Stage, date]:
    """Finish date of each milestone given stage durations."""
    t = order_date
    out = {}
    for s in DUR_STAGES:
        t = t + timedelta(days=d[s])
        out[s] = t
        if s == Stage.SUBMITTAL_REVIEW:
            out[Stage.RELEASE] = t
    out[Stage.ON_SITE] = out[Stage.SHIPPING]
    return out


def random_attrs(cat, rng: np.random.Generator) -> tuple[bool, int, int]:
    custom = bool(rng.random() < 0.3)
    vmax = MAX_VOLT_LEVEL[cat]
    volt = int(rng.integers(0, vmax + 1)) if vmax else 0
    rating = int(rng.integers(0, 3))
    return custom, volt, rating


def make_history(truth: DurationTruth, vendors: list[VendorT], as_of: date, rng: np.random.Generator,
                 n_projects: int | None = None, rows_per_category: tuple[int, int] = (320, 420)
                 ) -> tuple[list[dict], list[dict]]:
    n_projects = n_projects or int(rng.integers(6, 13))
    vmap = {v.vendor_id: v for v in vendors}
    orders: list[OrderSpec] = []
    for cat in WORLD_CATEGORIES:
        vs = vendors_for(vendors, cat)
        w = np.array([v.history_weight for v in vs])
        n_rows = int(rng.integers(*rows_per_category))
        latest = as_of - timedelta(days=int(1.6 * truth.cats[cat].total_median_days))
        earliest = latest - timedelta(days=int(3.5 * 365))
        span = (latest - earliest).days
        for k in range(n_rows):
            v = vs[int(rng.choice(len(vs), p=w / w.sum()))]
            fac = v.factories[int(rng.integers(len(v.factories)))]
            custom, volt, rating = random_attrs(cat, rng)
            orders.append(OrderSpec(
                order_id=f"h_{cat.value[:6]}_{k:04d}", project_id=f"hist_{int(rng.integers(n_projects)) + 1:02d}",
                category=cat, custom_design=custom, voltage_level=volt, rating_bucket=rating,
                quantity=int(rng.choice([1, 1, 1, 2, 2, 3, 4])), vendor_id=v.vendor_id,
                factory_id=fac.factory_id, region=fac.region,
                order_date=earliest + timedelta(days=int(rng.integers(0, span + 1))),
            ))
    durs = truth.sample(orders, vmap, rng)

    order_rows, promise_rows = [], []
    for o in orders:
        d = durs[o.order_id]
        ms = milestone_dates(o.order_date, d)
        if ms[Stage.ON_SITE] > as_of:  # still open: not part of the completed history
            continue
        order_rows.append({
            "project_id": o.project_id, "item_id": o.order_id, "category": o.category.value,
            "custom_design": int(o.custom_design), "voltage_class": o.voltage_level,
            "rating_bucket": o.rating_bucket, "quantity": o.quantity, "manufacturer_id": o.vendor_id,
            "vendor_id": o.vendor_id, "factory_id": o.factory_id, "region": o.region,
            "order_date": o.order_date.isoformat(), **{f"{s.value}_days": d[s] for s in DUR_STAGES},
            "on_site_date": ms[Stage.ON_SITE].isoformat(),
        })
        v = vmap[o.vendor_id]
        for st in (Stage.SUBMITTAL_PREP, Stage.FAT, Stage.ON_SITE):
            for p in promise_sequence(o.order_id, v, st, o.order_date, ms[st], rng, project_id=o.project_id):
                promise_rows.append(_promise_row(p))
    order_rows.sort(key=lambda r: (r["order_date"], r["item_id"]))
    promise_rows.sort(key=lambda r: (r["stated_at"], r["item_id"], r["stage"]))
    return order_rows, promise_rows


def _promise_row(p: PromiseT) -> dict:
    return {"project_id": p.project_id, "item_id": p.item_id, "vendor_id": p.vendor_id, "stage": p.stage.value,
            "stated_at": p.stated_at.isoformat(), "promised_date": p.promised_date.isoformat(),
            "actual_date": p.actual_date.isoformat()}
