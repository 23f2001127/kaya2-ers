from datetime import date
from pathlib import Path

import pytest

from ers.common import io
from ers.common.confidence import decide_human, make_confidence
from ers.common.config import get_settings
from ers.common.dates import from_offset, last_business_day_of_month, to_offset
from ers.common.errors import TruthAccessError
from ers.common.rng import derive_seed
from ers.common.templates import format_days, format_money, format_mult


def test_dates():
    a = date(2026, 11, 30)
    assert to_offset(date(2026, 12, 10), a) == 10
    assert from_offset(10.4, a) == date(2026, 12, 10)
    assert last_business_day_of_month(2026, 1) == date(2026, 1, 30)  # Jan 31 2026 is a Saturday


def test_confidence_product_rule():
    c = make_confidence({"a": 0.5, "b": 0.8, "c": 1.4}, "test")
    assert c.score == pytest.approx(0.4)
    assert c.components["c"] == 1.0
    need, why = decide_human(c, 0.5)
    assert need and "below threshold" in why
    assert decide_human(make_confidence({"a": 0.9}, "t"), 0.5) == (False, None)


def test_truth_guard(tmp_path: Path):
    truth = tmp_path / "proj" / "_truth" / "x.json"
    truth.parent.mkdir(parents=True)
    io.write_json(truth, {"secret": 1})
    with pytest.raises(TruthAccessError):
        io.read_json(truth)
    # tests may opt in explicitly (as the eval harness does)
    assert io.read_json(truth, allow_truth=True) == {"secret": 1}
    assert io.guard_path(tmp_path / "proj" / "items.json")


def test_truth_guard_rejects_non_eval_module(tmp_path: Path):
    truth = tmp_path / "_truth" / "x.json"
    ns = {"__name__": "ers.specialists.reliability.service", "io": io, "p": truth}
    with pytest.raises(TruthAccessError):
        exec("io.guard_path(p, allow_truth=True)", ns)


def test_canonical_hash_stable():
    assert io.sha256_of({"b": 1, "a": 2}) == io.sha256_of({"a": 2, "b": 1})


def test_settings_load():
    s = get_settings()
    assert s.simulation.n_scenarios == 10_000
    assert s.thresholds.extractor == 0.6
    assert s.copula.loadings["factory"] == 0.4
    assert s.llm_model


def test_templates_and_seeds():
    assert format_money(1_900_000) == "$1.90M"
    assert format_money(85_000) == "$85k"
    assert format_days(1) == "1 day"
    assert format_mult(1.34).startswith("×1.34 (+34%")
    assert derive_seed(42, "a") == derive_seed(42, "a") != derive_seed(42, "b")
