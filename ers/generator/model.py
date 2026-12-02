"""Shared structures and constants for the synthetic world generator (MD §9).

Everything here is the *hidden truth* side. The engine never imports this module.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from ers.schema import EquipmentCategory as Cat
from ers.schema import Stage

GENERATOR_VERSION = "gen-0.1.0"
SYNTH = "(synthetic)"
FOOTER = "-- SYNTHETIC DOCUMENT FOR HACKATHON DEMO --"

WORLD_CATEGORIES: tuple[Cat, ...] = (
    Cat.MV_SWITCHGEAR, Cat.LV_SWITCHBOARD, Cat.UNIT_SUB_TRANSFORMER, Cat.POWER_TRANSFORMER,
    Cat.GENERATOR, Cat.UPS, Cat.CHILLER, Cat.BUSWAY,
)
DUR_STAGES: tuple[Stage, ...] = (
    Stage.SUBMITTAL_PREP, Stage.SUBMITTAL_REVIEW, Stage.FABRICATION, Stage.FAT, Stage.SHIPPING,
)
PROMISE_STAGES: tuple[Stage, ...] = (Stage.SUBMITTAL_PREP, Stage.FAT, Stage.ON_SITE)

TAG_PREFIX: dict[Cat, str] = {
    Cat.MV_SWITCHGEAR: "MVS", Cat.LV_SWITCHBOARD: "SB", Cat.UNIT_SUB_TRANSFORMER: "TX",
    Cat.POWER_TRANSFORMER: "MTX", Cat.GENERATOR: "GEN", Cat.UPS: "UPS", Cat.CHILLER: "CH", Cat.BUSWAY: "BW",
}
COMMODITY: dict[Cat, str] = {
    Cat.POWER_TRANSFORMER: "GOES", Cat.UNIT_SUB_TRANSFORMER: "GOES", Cat.MV_SWITCHGEAR: "COPPER",
    Cat.LV_SWITCHBOARD: "COPPER", Cat.BUSWAY: "COPPER", Cat.GENERATOR: "ENGINES", Cat.UPS: "ELECTRONICS",
    Cat.CHILLER: "HVAC",
}
REGIONS = ("DOMESTIC", "TRANSATLANTIC", "TRANSPACIFIC")
CAMPUS_HALL = "Campus"
CAMPUS_LETTER = "X"

# Per-hall item counts (min, max) and the campus main transformers (MD §9.3, scaled to 30–60 items).
HALL_COUNTS: dict[Cat, tuple[int, int]] = {
    Cat.MV_SWITCHGEAR: (1, 2), Cat.LV_SWITCHBOARD: (3, 5), Cat.UNIT_SUB_TRANSFORMER: (2, 3),
    Cat.GENERATOR: (3, 6), Cat.UPS: (3, 5), Cat.CHILLER: (2, 4), Cat.BUSWAY: (1, 1),
}
CAMPUS_COUNTS = (1, 2)

# Typical install durations (days, median) — assumptions.
INSTALL_DAYS: dict[Cat, float] = {
    Cat.MV_SWITCHGEAR: 14, Cat.LV_SWITCHBOARD: 7, Cat.UNIT_SUB_TRANSFORMER: 7, Cat.POWER_TRANSFORMER: 30,
    Cat.GENERATOR: 10, Cat.UPS: 7, Cat.CHILLER: 12, Cat.BUSWAY: 21,
}
# Unit price ranges (USD) — assumptions, stated in DATASET.md.
PRICE_RANGE: dict[Cat, tuple[float, float]] = {
    Cat.MV_SWITCHGEAR: (0.8e6, 1.5e6), Cat.LV_SWITCHBOARD: (0.15e6, 0.35e6),
    Cat.UNIT_SUB_TRANSFORMER: (0.25e6, 0.5e6), Cat.POWER_TRANSFORMER: (3.0e6, 6.0e6),
    Cat.GENERATOR: (1.0e6, 2.0e6), Cat.UPS: (0.3e6, 0.8e6), Cat.CHILLER: (0.5e6, 1.2e6),
    Cat.BUSWAY: (0.1e6, 0.3e6),
}

# Generic descriptions by (voltage level, rating bucket). No model numbers, ever.
VOLTAGE_TEXT: dict[Cat, tuple[str, str, str]] = {
    Cat.MV_SWITCHGEAR: ("5 kV", "15 kV", "35 kV"),
    Cat.LV_SWITCHBOARD: ("480 V", "480 V", "480 V"),
    Cat.UNIT_SUB_TRANSFORMER: ("12.47 kV", "24.9 kV", "34.5 kV"),
    Cat.POWER_TRANSFORMER: ("69 kV", "138 kV", "230 kV"),
    Cat.GENERATOR: ("480 V", "4.16 kV", "13.8 kV"),
    Cat.UPS: ("480 V", "480 V", "480 V"),
    Cat.CHILLER: ("480 V", "480 V", "480 V"),
    Cat.BUSWAY: ("480 V", "480 V", "480 V"),
}
RATING_TEXT: dict[Cat, tuple[str, str, str]] = {
    Cat.MV_SWITCHGEAR: ("1200 A", "2000 A", "3000 A"),
    Cat.LV_SWITCHBOARD: ("3000 A", "4000 A", "5000 A"),
    Cat.UNIT_SUB_TRANSFORMER: ("2.5 MVA", "3.0 MVA", "3.75 MVA"),
    Cat.POWER_TRANSFORMER: ("60 MVA", "80 MVA", "100 MVA"),
    Cat.GENERATOR: ("2.0 MW", "2.5 MW", "3.0 MW"),
    Cat.UPS: ("750 kW", "1.0 MW", "1.5 MW"),
    Cat.CHILLER: ("800 ton", "1000 ton", "1200 ton"),
    Cat.BUSWAY: ("3000 A", "4000 A", "5000 A"),
}
NOUN: dict[Cat, str] = {
    Cat.MV_SWITCHGEAR: "medium-voltage switchgear lineup", Cat.LV_SWITCHBOARD: "switchboard",
    Cat.UNIT_SUB_TRANSFORMER: "unit substation transformer", Cat.POWER_TRANSFORMER: "main power transformer",
    Cat.GENERATOR: "diesel standby generator", Cat.UPS: "UPS module", Cat.CHILLER: "air-cooled chiller",
    Cat.BUSWAY: "busway run",
}
MAX_VOLT_LEVEL: dict[Cat, int] = {c: (0 if len(set(v)) == 1 else 2) for c, v in VOLTAGE_TEXT.items()}


@dataclass
class FactoryT:
    factory_id: str
    region: str


@dataclass
class VendorT:
    vendor_id: str
    letter: str
    display_name: str
    categories: list[Cat]
    factories: list[FactoryT]
    bias: float
    sigma: float
    late_revealing: bool
    archetype: str
    manuf_effect: dict[str, float]  # category → u_m (log fabrication)
    history_weight: float

    @property
    def domain(self) -> str:
        return f"vendor-{self.letter.lower()}.example"


@dataclass
class OrderSpec:
    order_id: str
    project_id: str
    category: Cat
    custom_design: bool
    voltage_level: int
    rating_bucket: int
    quantity: int
    vendor_id: str
    factory_id: str
    region: str
    order_date: date
    hall: str | None = None


@dataclass
class PromiseT:
    item_id: str
    vendor_id: str
    stage: Stage
    stated_at: date
    promised_date: date
    actual_date: date
    horizon_days: float
    project_id: str = ""
    kind: str = "PROMISE"  # PROMISE | STATUS | CONFLICT_ECHO | RETRACTION
    meta: dict = field(default_factory=dict)
