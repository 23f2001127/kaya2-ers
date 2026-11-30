"""What drives a forecast (T3.2.6, MD §7.2): multiplicative effects exp(β_k·x_k) on the fabrication median."""

from __future__ import annotations

from functools import lru_cache

import numpy as np

from ers.common import provenance as prov
from ers.common.templates import format_mult
from ers.generator.durations import load_benchmarks
from ers.schema import DriverBreakdown, DriverEffect, Provenance, Stage
from ers.specialists.forecaster.features import REGIONS, FeatureRow, quarter_of


@lru_cache(maxsize=1)
def _bench() -> dict:
    return load_benchmarks()


def benchmark_provenance(category: str) -> list[Provenance]:
    row = _bench()["categories"].get(category)
    if not row:
        return []
    note = (f"market median {row['lead_time_median_weeks']} weeks order→on site"
            + (" (ASSUMPTION)" if row.get("assumption") else ""))
    return [prov.bench(row.get("source_url") or "data/benchmarks/lead_times.yaml", row.get("source_quote"), note)]


def breakdown(model, row: FeatureRow, stage: str = "FABRICATION") -> DriverBreakdown:
    m = model.stages[stage]
    knots, _ = model.knots_for(stage, row.category)
    sigma = m.sigma.get(row.category, m.sigma_pooled)
    ids = model.row_ids.get(row.category, [])
    rows_prov = prov.row(model.source, ids, note=f"{m.n_cat.get(row.category, 0)} training orders in category")
    cat_col = f"cat={row.category}"
    base = float(np.exp((m.coef(cat_col) if cat_col in m.cols else 0.0) + knots["p50"] * sigma))
    num = row.numeric()
    effects: list[DriverEffect] = []

    def add(feature: str, logm: float, note: str) -> None:
        mult = float(np.exp(logm))
        if abs(mult - 1) >= 0.005:
            effects.append(DriverEffect(feature=feature, multiplier=mult, note=f"{note} {format_mult(mult)}",
                                        provenance=[rows_prov]))

    if num["custom_design"]:
        add("custom_design", m.coef("custom_design"), "custom design")
    add("voltage_class", m.coef("voltage_class") * num["voltage_class"], f"voltage class {int(num['voltage_class'])}")
    add("rating_bucket", m.coef("rating_bucket") * num["rating_bucket"], f"rating bucket {int(num['rating_bucket'])}")
    add("quantity", m.coef("log_quantity") * num["log_quantity"], f"quantity {int(round(np.exp(num['log_quantity'])))}")
    q = quarter_of(row.order_date)
    add("market", m.coef("order_quarter") * q,
        f"market tightness, order {row.order_date.year}Q{(row.order_date.month - 1) // 3 + 1} vs 2024Q1")
    reg = sum(m.coef(f"region={r}") * row.region_mix.get(r, 0.0) for r in REGIONS)
    if reg:
        add("region", reg, "factory region " + ", ".join(f"{k} {v:.0%}" for k, v in row.region_mix.items()))
    u, n = m.effect(row)
    if n:
        mult = float(np.exp(u))
        effects.append(DriverEffect(feature="manufacturer", multiplier=mult,
                                    note=f"manufacturer effect {format_mult(mult)} ({n} past orders, shrunk)",
                                    provenance=[rows_prov]))
    effects.sort(key=lambda e: -abs(np.log(e.multiplier)))
    return DriverBreakdown(stage=Stage(stage), baseline_days=base, effects=effects)
