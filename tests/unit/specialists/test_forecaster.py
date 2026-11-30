from datetime import date, timedelta

import numpy as np
import pytest

from ers.common.io import read_json
from ers.schema import EquipmentCategory, Item
from ers.schema.dist import QUANTILE_KEYS
from ers.specialists.forecaster import conformal
from ers.specialists.forecaster import service as F
from ers.specialists.forecaster.features import FeatureRow
from ers.specialists.forecaster.fit import ForecasterModel, fit_history
from ers.specialists.forecaster.model import fit_stage

CATS = ["GENERATOR", "UPS"]


def _sim(n, beta, rng, sigma=0.15, manuf_sd=0.1):
    rows, y = [], []
    manu = {f"m{k}": rng.normal(0, manuf_sd) for k in range(8)}
    for _ in range(n):
        cat = CATS[rng.integers(2)]
        r = FeatureRow(category=cat, custom_design=float(rng.random() < 0.3), voltage_class=float(rng.integers(0, 3)),
                       rating_bucket=float(rng.integers(0, 3)), quantity=float(rng.integers(1, 5)),
                       order_date=date(2020, 1, 1) + timedelta(days=int(rng.integers(0, 2000))),
                       manufacturer=f"m{rng.integers(8)}", region_mix={})
        num = r.numeric()
        mu = (5.5 if cat == "GENERATOR" else 5.8) + sum(beta[k] * num[k] for k in beta) + manu[r.manufacturer]
        rows.append(r)
        y.append(np.exp(mu + sigma * rng.standard_normal()))
    return rows, np.array(y), manu


def test_recovers_known_coefficients():
    beta = {"custom_design": 0.25, "voltage_class": 0.15, "rating_bucket": 0.06, "log_quantity": 0.05,
            "order_quarter": 0.01}
    rows, y, manu = _sim(3000, beta, np.random.default_rng(1))
    m = fit_stage("FABRICATION", rows, y, CATS)
    for k, v in beta.items():
        assert m.coef(k) == pytest.approx(v, abs=0.02), k
    est = {k.split("|")[0]: u for k, (u, n) in m.manuf.items() if k.endswith("GENERATOR")}
    true = [manu[k] for k in est]
    assert np.corrcoef(list(est.values()), true)[0, 1] > 0.8


def test_conformal_coverage_exchangeable():
    rng = np.random.default_rng(3)
    calib, test = rng.standard_t(5, 2000), rng.standard_t(5, 20000)
    kn = conformal.residual_knots(calib)
    cov = conformal.coverage(test, kn)
    for lv, c in cov.items():
        assert abs(c - float(lv)) < 0.03, (lv, c)
    vals = [kn[k] for k in QUANTILE_KEYS]
    assert vals == sorted(vals)


@pytest.fixture(scope="module")
def fmodel(world7) -> ForecasterModel:
    return fit_history(world7, persist=False)


@pytest.fixture(scope="module")
def items7(world7) -> list[Item]:
    return [Item.model_validate(i) for i in read_json(world7 / "items.json")]


def test_forecast_quantiles_monotone_and_truncated(fmodel, items7):
    as_of = date(2026, 12, 1)
    for it in items7[:10]:
        env = F.forecast_lead_time(it, as_of, fmodel)
        for s, dd in env.result.stages.items():
            q = [dd.quantiles[k] for k in QUANTILE_KEYS]
            assert q == sorted(q) and q[0] >= 0, (it.item_id, s)
            assert dd.provenance
        assert env.result.drivers.baseline_days > 0
    # an in-progress stage forecasts the REMAINING time: the longer it has run, the less remains at the median
    it = next(i for i in items7 if i.stage_record("FABRICATION").status == "IN_PROGRESS")
    a = F.forecast_lead_time(it, as_of, fmodel, stage_status={"FABRICATION": 10}).result.stages["FABRICATION"]
    b = F.forecast_lead_time(it, as_of, fmodel, stage_status={"FABRICATION": 300}).result.stages["FABRICATION"]
    assert b.quantiles["p50"] < a.quantiles["p50"]


def test_unseen_category_needs_human(fmodel, items7):
    it = items7[0].model_copy(update={"category": EquipmentCategory.PDU, "item_id": "PDU-A-01"})
    env = F.forecast_lead_time(it, date(2026, 12, 1), fmodel)
    assert env.needs_human and "not seen" in env.human_reason
    assert env.confidence.components["c_ood"] == 0.0


def test_order_by_earlier_for_higher_confidence(fmodel, items7):
    it = next((i for i in items7 if i.vendor_id is None), items7[0])
    as_of = date(2026, 12, 1)
    dates = [F.order_by_date(it, it.roj_date, fmodel, a, as_of=as_of).result.order_by for a in (0.5, 0.8, 0.9)]
    assert dates[0] > dates[1] > dates[2]


def test_heldout_coverage_reasonable(fmodel):
    for lv in ("0.5", "0.8", "0.9"):
        assert abs(fmodel.test_coverage[f"chain:{lv}"] - float(lv)) < 0.08


def test_model_round_trip(fmodel, items7):
    m2 = ForecasterModel.from_dict(fmodel.to_dict())
    a = F.forecast_lead_time(items7[3], date(2026, 12, 1), fmodel).result
    b = F.forecast_lead_time(items7[3], date(2026, 12, 1), m2).result
    assert a.model_dump() == b.model_dump()
