"""Fit the forecaster: project-level split → per-stage models → Mondrian conformal → held-out coverage."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np

from ers.common.config import ROOT, get_settings
from ers.common.io import read_csv, read_json, rel_path, sha256_of, write_json
from ers.common.rng import make_rng
from ers.schema import CalibrationInfo
from ers.specialists.forecaster import conformal
from ers.specialists.forecaster.features import FeatureRow, from_order_row
from ers.specialists.forecaster.model import StageModel, fit_stage

STAGES = ("SUBMITTAL_PREP", "SUBMITTAL_REVIEW", "FABRICATION", "FAT", "SHIPPING")
ORDERS_FILE = "orders.csv"
SPLIT_SEED = 20261130


@dataclass
class ForecasterModel:
    fit_id: str
    source: str
    categories: list[str]
    stages: dict[str, StageModel]
    knots: dict[str, dict[str, dict[str, float]]]          # stage → category|_pooled → residual knots
    calibration: dict[str, CalibrationInfo]                # "stage" → info (pooled view)
    calib_sizes: dict[str, dict[str, int]]
    test_coverage: dict[str, float]                        # "stage:level" and "chain:level"
    vendor_regions: dict[str, dict[str, float]]            # vendor → region mix (from history)
    split: dict[str, list[str]]
    row_ids: dict[str, list[int]] = field(default_factory=dict)  # category → training row numbers
    warnings: list[str] = field(default_factory=list)

    def knots_for(self, stage: str, category: str) -> tuple[dict[str, float], str]:
        k = self.knots[stage]
        return (k[category], "mondrian_conformal") if category in k else (k["_pooled"], "split_conformal")

    def coverage80(self, stage: str | None = None) -> float | None:
        key = f"{stage}:0.8" if stage else "chain:0.8"
        return self.test_coverage.get(key)

    def to_dict(self) -> dict:
        return {"fit_id": self.fit_id, "source": self.source, "categories": self.categories,
                "stages": {s: m.to_dict() for s, m in self.stages.items()}, "knots": self.knots,
                "calibration": {s: c.model_dump(mode="json") for s, c in self.calibration.items()},
                "calib_sizes": self.calib_sizes, "test_coverage": self.test_coverage,
                "vendor_regions": self.vendor_regions, "split": self.split, "row_ids": self.row_ids,
                "warnings": self.warnings}

    @classmethod
    def from_dict(cls, d: dict) -> ForecasterModel:
        return cls(fit_id=d["fit_id"], source=d["source"], categories=d["categories"],
                   stages={s: StageModel.from_dict(m) for s, m in d["stages"].items()}, knots=d["knots"],
                   calibration={s: CalibrationInfo.model_validate(c) for s, c in d["calibration"].items()},
                   calib_sizes=d["calib_sizes"], test_coverage=d["test_coverage"],
                   vendor_regions=d["vendor_regions"], split=d["split"], row_ids=d.get("row_ids", {}),
                   warnings=d.get("warnings", []))


def split_projects(project_ids: list[str], fractions=(0.6, 0.2, 0.2), seed: int = SPLIT_SEED
                   ) -> dict[str, list[str]]:
    ids = sorted(set(project_ids))
    perm = [ids[i] for i in make_rng(seed).permutation(len(ids))]
    n = len(ids)
    n_cal = max(1, round(fractions[1] * n))
    n_test = max(1, round(fractions[2] * n)) if n >= 3 else 0
    n_train = max(1, n - n_cal - n_test)
    return {"train": sorted(perm[:n_train]), "calib": sorted(perm[n_train:n_train + n_cal]),
            "test": sorted(perm[n_train + n_cal:])}


def _stage_days(rows: list[dict[str, str]], stage: str) -> np.ndarray:
    return np.array([float(r[f"{stage}_days"]) for r in rows])


def fit_orders(rows: list[dict[str, str]], source: str = "<rows>", n_mc: int = 4000) -> ForecasterModel:
    cfg = get_settings().forecaster
    for i, r in enumerate(rows, start=1):
        r["_row"] = str(i)
    split = split_projects([r["project_id"] for r in rows], tuple(cfg.split))
    part = {k: [r for r in rows if r["project_id"] in set(v)] for k, v in split.items()}
    cats = sorted({r["category"] for r in part["train"]})
    feats = {k: [from_order_row(r) for r in v] for k, v in part.items()}
    stages: dict[str, StageModel] = {}
    knots: dict[str, dict[str, dict[str, float]]] = {}
    calib: dict[str, CalibrationInfo] = {}
    sizes: dict[str, dict[str, int]] = {}
    test_cov: dict[str, float] = {}
    warnings: list[str] = []
    for s in STAGES:
        m = fit_stage(s, feats["train"], _stage_days(part["train"], s), cats)
        stages[s] = m
        fc = [f for f in feats["calib"] if f.category in cats]
        yc = np.log(np.maximum(_stage_days([r for r in part["calib"] if r["category"] in cats], s), 0.5))
        rc = (yc - m.mu(fc)) / m.sig(fc)
        kn, sz, w = conformal.calibrate(rc, np.array([f.category for f in fc]), cfg.mondrian_min_rows)
        knots[s], sizes[s] = kn, sz
        warnings += [f"{s}: {x}" for x in w]
        cov_cal = _coverage_by_cat(rc, [f.category for f in fc], kn)
        calib[s] = CalibrationInfo(method="mondrian_conformal" if len(kn) > 1 else "split_conformal",
                                   nominal_levels=list(cfg.levels), calib_set_size=int(rc.size),
                                   empirical_coverage=cov_cal)
        if part["test"]:
            ft = [f for f in feats["test"] if f.category in cats]
            yt = np.log(np.maximum(_stage_days([r for r in part["test"] if r["category"] in cats], s), 0.5))
            rt = (yt - m.mu(ft)) / m.sig(ft)
            for lv, v in _coverage_by_cat(rt, [f.category for f in ft], kn).items():
                test_cov[f"{s}:{lv}"] = v
    model = ForecasterModel(
        fit_id="", source=source, categories=cats, stages=stages, knots=knots, calibration=calib,
        calib_sizes=sizes, test_coverage=test_cov, vendor_regions=_vendor_regions(rows), split=split,
        row_ids=_row_ids(part["train"]), warnings=warnings)
    if part["test"]:
        model.test_coverage.update(chain_coverage(model, part["test"], n_mc))
    model.fit_id = "fc_" + sha256_of({"src": source, "n": len(rows), "beta": {s: m.beta for s, m in stages.items()},
                                      "knots": knots})[:12]
    return model


def _coverage_by_cat(r: np.ndarray, cats: list[str], kn: dict[str, dict[str, float]]) -> dict[str, float]:
    if r.size == 0:
        return {}
    hits = defaultdict(list)
    for ri, c in zip(r, cats, strict=True):
        k = kn.get(c, kn["_pooled"])
        for lv, (lo, hi) in conformal.LEVEL_KNOTS.items():
            hits[str(lv)].append(k[lo] <= ri <= k[hi])
    return {lv: float(np.mean(v)) for lv, v in hits.items()}


def _vendor_regions(rows: list[dict[str, str]]) -> dict[str, dict[str, float]]:
    cnt: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        if r.get("vendor_id") and r.get("region"):
            cnt[r["vendor_id"]][r["region"]] += 1
    return {v: {reg: n / sum(c.values()) for reg, n in sorted(c.items())} for v, c in cnt.items()}


def _row_ids(rows: list[dict[str, str]]) -> dict[str, list[int]]:
    out: dict[str, list[int]] = defaultdict(list)
    for r in rows:
        out[r["category"]].append(int(r["_row"]))
    return dict(out)


def stage_ppf_matrix(model: ForecasterModel, rows: list[FeatureRow], stage: str, u: np.ndarray) -> np.ndarray:
    """Quantile function of each row's stage duration at uniforms u[n_rows, n_draws] (vectorized)."""
    from ers.specialists.forecaster.predict import knot_arrays, table_ppf
    q = knot_arrays(model, rows, stage)
    return table_ppf(q, u)


def chain_coverage(model: ForecasterModel, test_rows: list[dict[str, str]], n_mc: int) -> dict[str, float]:
    """Coverage of the order→on-site chain (sum of stages, Monte Carlo) on held-out projects."""
    rows = [r for r in test_rows if r["category"] in model.categories]
    if not rows:
        return {}
    feats = [from_order_row(r) for r in rows]
    rng = make_rng(SPLIT_SEED + 1)
    total = np.zeros((len(rows), n_mc), dtype=np.float32)
    for s in STAGES:
        total += stage_ppf_matrix(model, feats, s, rng.random((len(rows), n_mc))).astype(np.float32)
    actual = sum(_stage_days(rows, s) for s in STAGES)
    out = {}
    for lv in conformal.LEVEL_KNOTS:
        a, b = (1 - lv) / 2, 1 - (1 - lv) / 2
        ql, qh = np.quantile(total, [a, b], axis=1)
        out[f"chain:{lv}"] = float(np.mean((actual >= ql) & (actual <= qh)))
    return out


def _history_dir(ref: str | Path) -> Path:
    p = Path(ref)
    if p.is_file():
        return p.parent
    if (p / "history").is_dir():
        return p / "history"
    return p


@lru_cache(maxsize=8)
def _fit_cached(path: str, mtime: float) -> ForecasterModel:
    f = Path(path) / ORDERS_FILE
    return fit_orders(read_csv(f), source=rel_path(f))


def fit_history(ref: str | Path, persist: bool = True) -> ForecasterModel:
    hdir = _history_dir(ref)
    f = hdir / ORDERS_FILE
    if not f.exists():
        raise FileNotFoundError(f"no {ORDERS_FILE} under {hdir}")
    model = _fit_cached(str(hdir.resolve()), f.stat().st_mtime)
    if persist:
        out = ROOT / "state" / "models" / f"forecaster_{model.fit_id}.json"
        if not out.exists():
            write_json(out, model.to_dict())
    return model


def load_model(path: str | Path) -> ForecasterModel:
    return ForecasterModel.from_dict(read_json(path))
