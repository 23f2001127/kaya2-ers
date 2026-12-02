"""True stage-duration model (T2.2, MD §9.3 step 3).

    log d_fab = ln(m_cat) + β_custom·custom + β_volt·volt + β_rating·rating + β_qty·ln(qty)
                + market(order quarter) + u_(vendor,cat) + σ_cat · Z
    Z from the copula: factory, commodity and logistics shocks (per half-year), with TRUE loadings drawn
    around the engine's defaults (±0.1), so truth and model share structure but not parameters.

Other stages are lognormal around the benchmark stage medians; submittal review sometimes loops.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import numpy as np
import yaml

from ers.common.config import ROOT
from ers.generator.model import COMMODITY, DUR_STAGES, MAX_VOLT_LEVEL, OrderSpec, VendorT
from ers.schema import EquipmentCategory as Cat
from ers.schema import Stage
from ers.specialists.simulator.copula import correlated_normals

BENCHMARK_PATH = ROOT / "data" / "benchmarks" / "lead_times.yaml"
Z90 = 1.2815515655446004


def load_benchmarks(path=BENCHMARK_PATH) -> dict:
    return yaml.safe_load(open(path, encoding="utf-8"))


def half_year(d: date) -> str:
    return f"{d.year}H{1 if d.month <= 6 else 2}"


def quarter_index(d: date) -> int:
    return (d.year - 2020) * 4 + (d.month - 1) // 3


@dataclass
class CategoryT:
    total_median_days: float
    fab_median_days: float
    fab_sigma: float
    stage_median: dict[Stage, float]
    stage_sigma: dict[Stage, float]


class DurationTruth:
    """Hidden truth of how long each stage takes."""

    def __init__(self, rng: np.random.Generator, benchmarks: dict | None = None,
                 default_loadings: dict[str, float] | None = None) -> None:
        self.bench = benchmarks or load_benchmarks()
        b = self.bench
        sm, ss = b["stage_medians_days"], b["stage_sigma"]
        self.cats: dict[Cat, CategoryT] = {}
        for cat_name, row in b["categories"].items():
            cat = Cat(cat_name)
            total = float(row["lead_time_median_weeks"]) * 7.0
            fat = float(sm["FAT"].get(cat_name, sm["FAT"]["default"]))
            ship = float(sm["SHIPPING"]["DOMESTIC"])
            other = float(sm["SUBMITTAL_PREP"]) + float(sm["SUBMITTAL_REVIEW"]) + fat + ship
            fab = max(total - other, 0.35 * total)
            s_total = np.log(float(row["p90_over_p50"])) / Z90
            self.cats[cat] = CategoryT(
                total_median_days=total, fab_median_days=fab,
                fab_sigma=float(np.clip(s_total * total / fab, 0.08, 0.6)),
                stage_median={Stage.SUBMITTAL_PREP: float(sm["SUBMITTAL_PREP"]),
                              Stage.SUBMITTAL_REVIEW: float(sm["SUBMITTAL_REVIEW"]), Stage.FAT: fat},
                stage_sigma={Stage.SUBMITTAL_PREP: float(ss["SUBMITTAL_PREP"]),
                             Stage.SUBMITTAL_REVIEW: float(ss["SUBMITTAL_REVIEW"]),
                             Stage.FAT: float(ss["FAT"]), Stage.SHIPPING: float(ss["SHIPPING"])},
            )
        self.ship_median = {k: float(v) for k, v in sm["SHIPPING"].items()}
        # feature effects (true, hidden)
        self.beta_custom = float(np.log(rng.uniform(1.2, 1.4)))
        self.beta_volt = float(np.log(rng.uniform(1.1, 1.3)))
        self.beta_rating = float(np.log(rng.uniform(1.02, 1.10)))
        self.beta_qty = 0.05
        # market tightness: random walk over quarters, anchored at 2025Q4 = 0
        steps = rng.normal(0.01, 0.03, 40)
        walk = np.cumsum(steps)
        self.market = walk - walk[quarter_index(date(2025, 10, 1))]
        d = default_loadings or {"factory": 0.4, "commodity": 0.25, "logistics": 0.2}
        self.loadings = {k: float(np.clip(v + rng.uniform(-0.1, 0.1), 0.0, 0.6)) for k, v in d.items()}
        self.p_review_loop = 0.2

    # ---------------------------------------------------------------- medians
    def market_effect(self, d: date) -> float:
        q = int(np.clip(quarter_index(d), 0, len(self.market) - 1))
        return float(self.market[q])

    def log_median(self, o: OrderSpec, stage: Stage, vendor: VendorT | None) -> float:
        c = self.cats[o.category]
        if stage == Stage.FABRICATION:
            # features are centred on the population mix, so the benchmark stays the market median
            vbar = 1.0 if MAX_VOLT_LEVEL[o.category] else 0.0
            lm = np.log(c.fab_median_days)
            lm += self.beta_custom * (o.custom_design - 0.3) + self.beta_volt * (o.voltage_level - vbar)
            lm += self.beta_rating * (o.rating_bucket - 1.0) + self.beta_qty * np.log(max(o.quantity, 1))
            lm += self.market_effect(o.order_date)
            if vendor is not None:
                lm += vendor.manuf_effect.get(o.category.value, 0.0)
            return float(lm)
        if stage == Stage.SHIPPING:
            base = self.ship_median[o.region]
            if o.category == Cat.POWER_TRANSFORMER:
                base *= 1.5  # oversize load / heavy haul
            return float(np.log(base))
        return float(np.log(c.stage_median[stage]))

    def sigma(self, cat: Cat, stage: Stage) -> float:
        c = self.cats[cat]
        return c.fab_sigma if stage == Stage.FABRICATION else c.stage_sigma[stage]

    def node_factors(self, o: OrderSpec, stage: Stage) -> dict[str, float]:
        hy = half_year(o.order_date)
        lam = self.loadings
        if stage == Stage.FABRICATION:
            return {f"fac:{o.factory_id}:{hy}": lam["factory"],
                    f"cmdty:{COMMODITY[o.category]}:{hy}": lam["commodity"]}
        if stage == Stage.FAT:
            return {f"fac:{o.factory_id}:{hy}": 0.5 * lam["factory"]}
        if stage == Stage.SHIPPING:
            return {f"log:{o.region}:{hy}": lam["logistics"]}
        return {}

    # ---------------------------------------------------------------- sampling
    def sample(self, orders: list[OrderSpec], vendors: dict[str, VendorT], rng: np.random.Generator,
               z_override: np.ndarray | None = None) -> dict[str, dict[Stage, int]]:
        """One joint realisation (shared factor shocks) of every order's stage durations, in whole days."""
        nodes = [(o, s) for o in orders for s in DUR_STAGES]
        if not nodes:
            return {}
        z = z_override if z_override is not None else correlated_normals(
            1, [self.node_factors(o, s) for o, s in nodes], rng)[0]
        loop = rng.random(len(orders)) < self.p_review_loop
        loop_days = rng.uniform(10, 20, len(orders))
        out: dict[str, dict[Stage, int]] = {}
        for k, (o, s) in enumerate(nodes):
            x = np.exp(self.log_median(o, s, vendors.get(o.vendor_id)) + self.sigma(o.category, s) * z[k])
            oi = k // len(DUR_STAGES)
            if s == Stage.SUBMITTAL_REVIEW and loop[oi]:
                x += loop_days[oi]
            out.setdefault(o.order_id, {})[s] = max(1, int(round(x)))
        return out

    def summary(self) -> dict:
        return {
            "beta_custom": self.beta_custom, "beta_volt": self.beta_volt, "beta_rating": self.beta_rating,
            "beta_qty": self.beta_qty, "loadings": self.loadings, "p_review_loop": self.p_review_loop,
            "market_by_quarter": {f"{2020 + q // 4}Q{q % 4 + 1}": float(m) for q, m in enumerate(self.market)},
            "categories": {c.value: {"fab_median_days": v.fab_median_days, "fab_sigma": v.fab_sigma,
                                     "total_median_days": v.total_median_days} for c, v in self.cats.items()},
        }
