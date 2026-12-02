"""S2 Lead-Time Forecaster: service functions (T3.2.7, MD §7.2).

    fit_forecaster(history_ref)                                  → Envelope[FitReport]
    forecast_lead_time(item, as_of, history, stage_status=None)  → Envelope[ItemForecast]
    order_by_date(item, roj_date, history, confidence_level=0.9) → Envelope[OrderByResult]
    explain_forecast(item, history)                              → Envelope[DriverBreakdown]
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np

from ers.audit.log import audited
from ers.common import provenance as prov
from ers.common.confidence import make_confidence
from ers.common.config import get_settings
from ers.common.dist import from_lognormal, from_quantiles, from_samples
from ers.common.envelope import make_envelope
from ers.generator.durations import Z90
from ers.schema import (
    DriverBreakdown,
    DurationDistribution,
    Envelope,
    FitReport,
    Item,
    ItemForecast,
    OrderByResult,
    Provenance,
    Stage,
)
from ers.schema.dist import QUANTILE_KEYS
from ers.specialists.forecaster.drivers import _bench, benchmark_provenance, breakdown
from ers.specialists.forecaster.features import NUMERIC, FeatureRow, from_item
from ers.specialists.forecaster.fit import STAGES, ForecasterModel, fit_history
from ers.specialists.forecaster.orderby import chain_samples, order_by
from ers.specialists.forecaster.predict import knot_arrays
from ers.specialists.forecaster.truncation import remaining

SPECIALIST = "forecaster"
MODEL_NAME = "ers-forecaster-loglinear-eb-conformal"
MODEL_VERSION = "1.0"
QUARTER_EXTRAPOLATION = 8  # quarters beyond the training range still accepted (market proxy)


def _model(history: str | Path | ForecasterModel) -> ForecasterModel:
    return history if isinstance(history, ForecasterModel) else fit_history(history)


def _region_mix(model: ForecasterModel, vendor_id: str | None) -> dict[str, float]:
    if vendor_id and vendor_id in model.vendor_regions:
        return model.vendor_regions[vendor_id]
    agg: dict[str, float] = {}
    for mix in model.vendor_regions.values():
        for k, v in mix.items():
            agg[k] = agg.get(k, 0.0) + v / len(model.vendor_regions)
    return agg


def feature_row(model: ForecasterModel, item: Item, as_of: date, vendor_id: str | None = None) -> FeatureRow:
    vid = vendor_id if vendor_id is not None else item.vendor_id
    reg = item.attributes.get("ship_region")
    mix = {str(reg): 1.0} if reg and vid == item.vendor_id else _region_mix(model, vid)
    return from_item(item, as_of, mix, manufacturer=vid)


def ood_reasons(model: ForecasterModel, row: FeatureRow) -> list[str]:
    if row.category not in model.categories:
        return [f"category {row.category} not seen in training history"]
    out = []
    rng = model.stages["FABRICATION"].ranges
    num = row.numeric()
    for k in NUMERIC:
        lo, hi = rng[k]
        if k == "order_quarter":
            hi += QUARTER_EXTRAPOLATION
        if not (lo - 1e-9 <= num[k] <= hi + 1e-9):
            out.append(f"{k}={num[k]:g} outside training range [{lo:g}, {hi:g}]")
    return out


def _model_prov(model: ForecasterModel, note: str | None = None) -> Provenance:
    return prov.model(MODEL_NAME, MODEL_VERSION, note=(note or f"fit {model.fit_id}; split by project "
                                                       f"(train {len(model.split['train'])}, calib "
                                                       f"{len(model.split['calib'])}, test {len(model.split['test'])})"))


def stage_distribution(model: ForecasterModel, row: FeatureRow, stage: str) -> DurationDistribution:
    q = knot_arrays(model, [row], stage)[0]
    _, method = model.knots_for(stage, row.category)
    cal = model.calibration[stage].model_copy(update={"method": method})
    ids = model.row_ids.get(row.category, [])
    provs = [prov.row(model.source, ids, note=f"{len(ids)} training orders, {row.category}"), _model_prov(model)]
    if stage == "FABRICATION":
        provs += benchmark_provenance(row.category)
    return from_quantiles(dict(zip(QUANTILE_KEYS, map(float, q), strict=True)), provs, calibration=cal)


def benchmark_prior(category: str, stage: str) -> DurationDistribution:
    """Wide benchmark-only prior for an unseen category (σ inflated ×1.5)."""
    b = _bench()
    row = b["categories"].get(category)
    sm, ss = b["stage_medians_days"], b["stage_sigma"]
    provs = benchmark_provenance(category) or [prov.input_ref("data/benchmarks/lead_times.yaml")]
    provs.append(prov.model(MODEL_NAME, MODEL_VERSION, note="benchmark-only wide prior (unseen category)"))
    if stage == "FABRICATION":
        total = float(row["lead_time_median_weeks"]) * 7 if row else 365.0
        other = float(sm["SUBMITTAL_PREP"]) + float(sm["SUBMITTAL_REVIEW"]) + float(sm["FAT"]["default"]) \
            + float(sm["SHIPPING"]["DOMESTIC"])
        fab = max(total - other, 0.35 * total)
        s = 1.5 * (np.log(float(row["p90_over_p50"])) / Z90 if row else 0.3) * total / fab
        return from_lognormal(float(np.log(fab)), float(np.clip(s, 0.1, 0.9)), provs)
    med = {"SUBMITTAL_PREP": sm["SUBMITTAL_PREP"], "SUBMITTAL_REVIEW": sm["SUBMITTAL_REVIEW"],
           "FAT": sm["FAT"]["default"], "SHIPPING": sm["SHIPPING"]["DOMESTIC"]}[stage]
    return from_lognormal(float(np.log(float(med))), 1.5 * float(ss[stage]), provs)


def _elapsed(item: Item, as_of: date, stage_status: dict[str, float] | None) -> dict[str, float | None]:
    """stage → elapsed days (0 = not started), or None if complete."""
    out: dict[str, float | None] = {}
    for s in STAGES:
        rec = item.stage_record(Stage(s))
        if stage_status and s in stage_status:
            out[s] = stage_status[s]
        elif rec is None or rec.status == "NOT_STARTED":
            out[s] = 0.0
        elif rec.status == "COMPLETE":
            out[s] = None
        else:
            out[s] = float(max((as_of - rec.actual_start).days, 0)) if rec.actual_start else 0.0
    return out


def _confidence(model: ForecasterModel, row: FeatureRow, ood: list[str]):
    sm = model.stages["FABRICATION"]
    u, n_m = sm.effect(row)
    n_eff = n_m if row.manufacturer and n_m else sm.n_cat.get(row.category, 0)
    cov80 = model.coverage80() or model.calibration["FABRICATION"].empirical_coverage.get("0.8", 0.8)
    comps = {"c_data": min(1.0, n_eff / 50.0), "c_calib": 1.0 - abs(cov80 - 0.8) / 0.2,
             "c_ood": 0.0 if ood else 1.0}
    basis = ("c_data = min(1, n_eff/50) [n_eff = training rows for this manufacturer+category, else category] · "
             "c_calib = 1 − |coverage80 − 0.8|/0.2 [held-out projects] · c_ood")
    return make_confidence(comps, basis), n_eff


def _forecast(model: ForecasterModel, item: Item, as_of: date, stage_status=None, vendor_id: str | None = None):
    row = feature_row(model, item, as_of, vendor_id)
    ood = ood_reasons(model, row)
    unseen = row.category not in model.categories
    elapsed = _elapsed(item, as_of, stage_status)
    stages: dict[Stage, DurationDistribution] = {}
    for s, e in elapsed.items():
        if e is None:
            continue
        dd = benchmark_prior(row.category, s) if unseen else stage_distribution(model, row, s)
        if e > 0:
            dd = remaining(dd, e, [prov.input_ref(f"{item.item_id}:{s}",
                                                  note=f"in progress {e:.0f} days at {as_of.isoformat()}")])
        stages[Stage(s)] = dd
    return row, ood, stages


@audited(SPECIALIST, "fit_forecaster")
def fit_forecaster(history_ref: str | Path) -> Envelope[FitReport]:
    m = fit_history(history_ref)
    n = {k: sum(1 for _ in v) for k, v in m.split.items()}
    ids = [i for v in m.row_ids.values() for i in v]
    provs = [prov.row(m.source, ids, note=f"projects train {m.split['train']}, calib {m.split['calib']}, "
                                          f"test {m.split['test']}"), _model_prov(m)]
    sm = m.stages["FABRICATION"]
    rep = FitReport(fit_id=m.fit_id, n_train=sm.n_train, n_calib=m.calibration["FABRICATION"].calib_set_size,
                    n_test=0, calibration=m.calibration, test_coverage=m.test_coverage, warnings=m.warnings,
                    provenance=provs)
    cov80 = m.coverage80() or 0.8
    conf = make_confidence({"c_calib": 1.0 - abs(cov80 - 0.8) / 0.2},
                           "1 − |held-out chain coverage80 − 0.8| / 0.2")
    warn = list(m.warnings) + [f"{len(n)} folds: {n}"]
    return make_envelope(SPECIALIST, "fit_forecaster", date.today(), rep, conf, provs,
                         get_settings().thresholds.forecaster, warnings=warn, model_version=m.fit_id)


@audited(SPECIALIST, "forecast_lead_time")
def forecast_lead_time(item: Item, as_of: date, history: str | Path | ForecasterModel,
                       stage_status: dict[str, float] | None = None, vendor_id: str | None = None
                       ) -> Envelope[ItemForecast]:
    m = _model(history)
    row, ood, stages = _forecast(m, item, as_of, stage_status, vendor_id)
    conf, n_eff = _confidence(m, row, ood)
    drivers = (breakdown(m, row) if row.category in m.categories
               else DriverBreakdown(baseline_days=float(stages[Stage.FABRICATION].quantiles["p50"])
                                    if Stage.FABRICATION in stages else 0.0))
    fc = ItemForecast(item_id=item.item_id, stages=stages, drivers=drivers, data_sufficiency={
        "n_eff": n_eff, "n_category": m.stages["FABRICATION"].n_cat.get(row.category, 0),
        "coverage80_heldout": m.coverage80() or -1.0, "fit_id": m.fit_id})
    provs = [p for dd in stages.values() for p in dd.provenance]
    warnings = []
    if n_eff < 10 and not ood:
        warnings.append(f"only {n_eff} past orders for this manufacturer+category; shrunk to the category level")
    return make_envelope(SPECIALIST, "forecast_lead_time", as_of, fc, conf, provs or [_model_prov(m)],
                         get_settings().thresholds.forecaster, extra_human_reasons=ood, warnings=warnings,
                         model_version=m.fit_id)


@audited(SPECIALIST, "order_by_date")
def order_by_date(item: Item, roj_date: date, history: str | Path | ForecasterModel, confidence_level: float = 0.9,
                  as_of: date | None = None, vendor_id: str | None = None, seed: int = 0
                  ) -> Envelope[OrderByResult]:
    m = _model(history)
    as_of = as_of or date.today()
    row, ood, stages = _forecast(m, item, as_of, None, vendor_id)
    chain = chain_samples(list(stages.values()), 20_000, seed)
    ob, q = order_by(roj_date, chain, confidence_level)
    provs = [_model_prov(m, note=f"Monte Carlo sum of {len(stages)} stages, N=20000, seed {seed}; "
                               f"Q({confidence_level:.2f}) = {q:.0f} days")]
    provs += [p for dd in stages.values() for p in dd.provenance][:8]
    res = OrderByResult(item_id=item.item_id, confidence_level=confidence_level, roj_date=roj_date, order_by=ob,
                        chain=from_samples(chain, provs), provenance=provs)
    conf, _ = _confidence(m, row, ood)
    warnings = [] if ob >= as_of else [f"order-by date {ob.isoformat()} is already past (as of {as_of.isoformat()})"]
    return make_envelope(SPECIALIST, "order_by_date", as_of, res, conf, provs, get_settings().thresholds.forecaster,
                         extra_human_reasons=ood, warnings=warnings, seed=seed, model_version=m.fit_id)


@audited(SPECIALIST, "explain_forecast")
def explain_forecast(item: Item, history: str | Path | ForecasterModel, as_of: date | None = None
                     ) -> Envelope[DriverBreakdown]:
    m = _model(history)
    as_of = as_of or date.today()
    row = feature_row(m, item, as_of)
    ood = ood_reasons(m, row)
    if row.category not in m.categories:
        bd = DriverBreakdown(baseline_days=float(benchmark_prior(row.category, "FABRICATION").quantiles["p50"]))
    else:
        bd = breakdown(m, row)
    provs = [p for e in bd.effects for p in e.provenance] + benchmark_provenance(row.category) + [_model_prov(m)]
    conf, _ = _confidence(m, row, ood)
    return make_envelope(SPECIALIST, "explain_forecast", as_of, bd, conf, provs,
                         get_settings().thresholds.forecaster, extra_human_reasons=ood, model_version=m.fit_id)
