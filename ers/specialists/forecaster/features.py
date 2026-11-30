"""Design matrix for the log-linear stage-duration model (T3.2.1, MD §7.2).

Columns: one-hot category (the per-category intercepts), custom_design, voltage_class (ordinal), rating_bucket
(ordinal), log quantity, order quarter (centred; the market-tightness proxy), and shipping region one-hot
(DOMESTIC is the baseline). Manufacturer ids are kept separately for the empirical-Bayes random effect.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

import numpy as np

from ers.schema import EquipmentCategory, Item

NUMERIC = ("custom_design", "voltage_class", "rating_bucket", "log_quantity", "order_quarter")
REGIONS = ("TRANSATLANTIC", "TRANSPACIFIC")  # DOMESTIC = baseline
QUARTER_ORIGIN = 2024 * 4  # quarters are centred on 2024Q1


def quarter_of(d: date) -> float:
    return float(d.year * 4 + (d.month - 1) // 3 - QUARTER_ORIGIN)


@dataclass
class FeatureRow:
    category: str
    custom_design: float
    voltage_class: float
    rating_bucket: float
    quantity: float
    order_date: date
    manufacturer: str | None
    region_mix: dict[str, float] = field(default_factory=dict)  # region → weight (sums to 1)

    def numeric(self) -> dict[str, float]:
        return {"custom_design": self.custom_design, "voltage_class": self.voltage_class,
                "rating_bucket": self.rating_bucket, "log_quantity": float(np.log(max(self.quantity, 1.0))),
                "order_quarter": quarter_of(self.order_date)}


def columns(categories: list[str]) -> list[str]:
    return [f"cat={c}" for c in categories] + list(NUMERIC) + [f"region={r}" for r in REGIONS]


def design(rows: list[FeatureRow], categories: list[str]) -> np.ndarray:
    cols = columns(categories)
    idx = {c: i for i, c in enumerate(cols)}
    X = np.zeros((len(rows), len(cols)))
    for k, r in enumerate(rows):
        if f"cat={r.category}" in idx:
            X[k, idx[f"cat={r.category}"]] = 1.0
        for name, v in r.numeric().items():
            X[k, idx[name]] = v
        for reg, w in r.region_mix.items():
            if f"region={reg}" in idx:
                X[k, idx[f"region={reg}"]] = w
    return X


def from_order_row(r: dict[str, str]) -> FeatureRow:
    return FeatureRow(
        category=r["category"], custom_design=float(r["custom_design"]), voltage_class=float(r["voltage_class"]),
        rating_bucket=float(r["rating_bucket"]), quantity=float(r["quantity"]),
        order_date=date.fromisoformat(r["order_date"]), manufacturer=r.get("manufacturer_id") or r.get("vendor_id"),
        region_mix={r["region"]: 1.0} if r.get("region") else {},
    )


def item_order_date(item: Item, as_of: date) -> date:
    """The order date is the start of the first stage; an item not yet ordered is assumed ordered at as_of."""
    for s in item.stages:
        if s.actual_start is not None:
            return s.actual_start
    return as_of


def from_item(item: Item, as_of: date, region_mix: dict[str, float] | None = None,
              manufacturer: str | None = None) -> FeatureRow:
    a = item.attributes
    cat = item.category.value if isinstance(item.category, EquipmentCategory) else str(item.category)
    return FeatureRow(
        category=cat, custom_design=float(bool(a.get("custom_design", False))),
        voltage_class=float(a.get("voltage_class", 0.0)), rating_bucket=float(a.get("rating_bucket", 0.0)),
        quantity=float(a.get("quantity", 1.0)), order_date=item_order_date(item, as_of),
        manufacturer=manufacturer if manufacturer is not None else item.vendor_id, region_mix=region_mix or {},
    )
