"""Fit every vendor's slip posterior from a resolved-promise table (MD §7.3).

The table is `history/promises.csv` (any compatible table works): project_id, item_id, vendor_id, stage,
stated_at, promised_date, actual_date. Categories come from `history/orders.csv` (item → category) and, when
available, `vendors.json`. Only resolved promises with a positive horizon are used.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from pathlib import Path

import numpy as np

from ers.common.config import get_settings
from ers.common.io import read_csv, read_json, rel_path, sha256_of
from ers.schema import RevisionMomentum
from ers.specialists.reliability import posterior as P
from ers.specialists.reliability.momentum import momentum

PROMISE_FILE = "promises.csv"


def _ord(s: str) -> int:
    return date.fromisoformat(s).toordinal()


@dataclass
class VendorData:
    vendor_id: str
    rows: np.ndarray            # 1-based data-row numbers in promises.csv
    item_ids: np.ndarray
    stages: np.ndarray
    stated: np.ndarray          # ordinal days
    promised: np.ndarray
    actual: np.ndarray

    @property
    def horizon(self) -> np.ndarray:
        return (self.promised - self.stated).astype(float)

    @property
    def slip(self) -> np.ndarray:
        return (self.actual - self.promised).astype(float)


@dataclass
class ReliabilityModel:
    source: str
    fit_id: str
    vendors: dict[str, VendorData]
    categories: dict[str, list[str]]             # vendor → categories
    names: dict[str, str]                        # vendor → display name
    priors: dict[str, P.Prior]                   # category → prior
    posteriors: dict[str, P.Posterior]
    momenta: dict[str, RevisionMomentum] = field(default_factory=dict)
    raw: dict[str, tuple[float, float, float, float]] = field(default_factory=dict)
    last_date: date | None = None

    def name(self, vendor_id: str) -> str:
        return self.names.get(vendor_id, vendor_id)

    def prior_for(self, vendor_id: str) -> P.Prior:
        """Average of the category priors of the vendor's categories (pooled prior if none are known)."""
        cats = [c for c in self.categories.get(vendor_id, []) if c in self.priors]
        if not cats:
            return self.priors["_pooled"]
        ps = [self.priors[c] for c in cats]
        p0 = ps[0]
        return P.Prior(m0=float(np.mean([p.m0 for p in ps])), kappa0=float(np.mean([p.kappa0 for p in ps])),
                       a0=p0.a0, b0=p0.b0)

    def posterior(self, vendor_id: str) -> P.Posterior:
        if vendor_id in self.posteriors:
            return self.posteriors[vendor_id]
        return P.prior_posterior(self.prior_for(vendor_id))


def _load_categories(history_dir: Path) -> tuple[dict[str, list[str]], dict[str, str], dict[str, str]]:
    """(vendor → categories, vendor → display name, item → category)."""
    cats: dict[str, set[str]] = defaultdict(set)
    names: dict[str, str] = {}
    item_cat: dict[str, str] = {}
    orders = history_dir / "orders.csv"
    if orders.exists():
        for r in read_csv(orders):
            cats[r["vendor_id"]].add(r["category"])
            item_cat[r["item_id"]] = r["category"]
    world = history_dir.parent
    if (world / "vendors.json").exists():
        for v in read_json(world / "vendors.json"):
            cats[v["vendor_id"]].update(v.get("categories", []))
            names[v["vendor_id"]] = v.get("display_name", v["vendor_id"])
    if (world / "items.json").exists():
        for it in read_json(world / "items.json"):
            item_cat[it["item_id"]] = it["category"]
    return {k: sorted(v) for k, v in cats.items()}, names, item_cat


def fit_rows(rows: list[dict[str, str]], categories: dict[str, list[str]], names: dict[str, str],
             source: str = "<rows>") -> ReliabilityModel:
    cfg = get_settings().reliability
    by_vendor: dict[str, list[tuple]] = defaultdict(list)
    last = 0
    for i, r in enumerate(rows, start=1):
        if not r.get("actual_date") or not r.get("promised_date") or not r.get("vendor_id"):
            continue
        t, p, a = _ord(r["stated_at"]), _ord(r["promised_date"]), _ord(r["actual_date"])
        if p - t <= 0:
            continue
        last = max(last, a)
        by_vendor[r["vendor_id"]].append((i, r["item_id"], r["stage"], t, p, a))
    vendors: dict[str, VendorData] = {}
    for v, lst in by_vendor.items():
        arr = list(zip(*lst, strict=True))
        vendors[v] = VendorData(v, np.array(arr[0]), np.array(arr[1], dtype=object), np.array(arr[2], dtype=object),
                                np.array(arr[3]), np.array(arr[4]), np.array(arr[5]))
    # raw per-vendor estimates → empirical-Bayes priors per category
    raw: dict[str, tuple[float, float, float, float]] = {}
    for v, d in vendors.items():
        x, z = P.transform(d.horizon, d.slip)
        w = P.item_weights(d.item_ids)
        b, var_b, s2 = P.raw_bias(x, z, w)
        raw[v] = (b, var_b, s2, float(w.sum()))
    priors: dict[str, P.Prior] = {"_pooled": P.empirical_prior(list(raw.values()), cfg.a0, cfg.b0, cfg.kappa0)}
    all_cats = sorted({c for cs in categories.values() for c in cs})
    for c in all_cats:
        members = [raw[v] for v in raw if c in categories.get(v, [])]
        pc = P.empirical_prior(members, cfg.a0, cfg.b0, cfg.kappa0)
        # κ0 needs several vendors; borrow the pooled one when the category has too few
        if sum(1 for m in members if m[3] >= 3) < 4:
            pc = P.Prior(m0=pc.m0 if members else priors["_pooled"].m0, kappa0=priors["_pooled"].kappa0,
                         a0=cfg.a0, b0=cfg.b0)
        priors[c] = pc
    model = ReliabilityModel(source=source, fit_id="", vendors=vendors, categories=categories, names=names,
                             priors=priors, posteriors={}, raw=raw,
                             last_date=date.fromordinal(last) if last else None)
    for v, d in vendors.items():
        x, z = P.transform(d.horizon, d.slip)
        model.posteriors[v] = P.update(model.prior_for(v), x, z, P.item_weights(d.item_ids))
        keys = np.char.add(np.char.add(d.item_ids.astype(str), "|"), d.stages.astype(str))
        model.momenta[v] = momentum(keys, d.stated, d.promised)
    model.fit_id = "rel_" + sha256_of({"src": source, "n": len(rows),
                                       "post": {v: p.to_dict() for v, p in sorted(model.posteriors.items())}})[:12]
    return model


def _history_dir(ref: str | Path) -> Path:
    p = Path(ref)
    if p.is_file():
        return p.parent
    if (p / "history").is_dir():
        return p / "history"
    return p


@lru_cache(maxsize=8)
def _fit_cached(path: str, mtime: float) -> ReliabilityModel:
    hdir = Path(path)
    rows = read_csv(hdir / PROMISE_FILE)
    cats, names, _ = _load_categories(hdir)
    return fit_rows(rows, cats, names, source=rel_path(hdir / PROMISE_FILE))


def fit_history(ref: str | Path) -> ReliabilityModel:
    """Fit (cached by path + modification time) from a world dir, its history dir, or a promises.csv path."""
    hdir = _history_dir(ref)
    f = hdir / PROMISE_FILE
    if not f.exists():
        raise FileNotFoundError(f"no {PROMISE_FILE} under {hdir}")
    return _fit_cached(str(hdir.resolve()), f.stat().st_mtime)
