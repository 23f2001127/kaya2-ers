"""Per-stage log-linear ridge + empirical-Bayes manufacturer effect (T3.2.2, MD §7.2).

    log y = β_cat + Σ_k β_k x_k + u_(manufacturer, category) + ε,   ε ~ N(0, σ²_cat)

Ridge is solved in closed form (category intercepts unpenalized, equivalent to sklearn `Ridge` with a per-
category intercept). The manufacturer effect shrinks each group's mean residual toward 0 with weight
n_m / (n_m + σ²/τ²); τ² by method of moments (var of group means − mean sampling variance), floored at 1e-4.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

import numpy as np

from ers.specialists.forecaster.features import NUMERIC, FeatureRow, columns, design

RIDGE_ALPHA = 1.0
TAU2_FLOOR = 1e-4


def manuf_key(manufacturer: str | None, category: str) -> str | None:
    return f"{manufacturer}|{category}" if manufacturer else None


@dataclass
class StageModel:
    stage: str
    categories: list[str]
    beta: list[float]
    sigma: dict[str, float]                       # category → residual σ (after the manufacturer effect)
    sigma_pooled: float
    tau2: float
    manuf: dict[str, tuple[float, int]]           # "manufacturer|category" → (shrunk effect u, n)
    n_cat: dict[str, int]
    ranges: dict[str, tuple[float, float]]        # numeric feature → (min, max) seen in training
    n_train: int

    @property
    def cols(self) -> list[str]:
        return columns(self.categories)

    def coef(self, name: str) -> float:
        return self.beta[self.cols.index(name)]

    def linear(self, rows: list[FeatureRow]) -> np.ndarray:
        return design(rows, self.categories) @ np.asarray(self.beta)

    def effect(self, r: FeatureRow) -> tuple[float, int]:
        key = manuf_key(r.manufacturer, r.category)
        return self.manuf.get(key, (0.0, 0)) if key else (0.0, 0)

    def mu(self, rows: list[FeatureRow]) -> np.ndarray:
        return self.linear(rows) + np.array([self.effect(r)[0] for r in rows])

    def sig(self, rows: list[FeatureRow]) -> np.ndarray:
        return np.array([self.sigma.get(r.category, self.sigma_pooled) for r in rows])

    def to_dict(self) -> dict:
        return {"stage": self.stage, "categories": self.categories, "beta": self.beta, "sigma": self.sigma,
                "sigma_pooled": self.sigma_pooled, "tau2": self.tau2,
                "manuf": {k: [u, n] for k, (u, n) in self.manuf.items()}, "n_cat": self.n_cat,
                "ranges": {k: list(v) for k, v in self.ranges.items()}, "n_train": self.n_train}

    @classmethod
    def from_dict(cls, d: dict) -> StageModel:
        return cls(stage=d["stage"], categories=list(d["categories"]), beta=list(d["beta"]), sigma=dict(d["sigma"]),
                   sigma_pooled=float(d["sigma_pooled"]), tau2=float(d["tau2"]),
                   manuf={k: (float(v[0]), int(v[1])) for k, v in d["manuf"].items()}, n_cat=dict(d["n_cat"]),
                   ranges={k: (float(v[0]), float(v[1])) for k, v in d["ranges"].items()}, n_train=int(d["n_train"]))


def ridge(X: np.ndarray, y: np.ndarray, n_unpenalized: int, alpha: float = RIDGE_ALPHA) -> np.ndarray:
    pen = np.ones(X.shape[1])
    pen[:n_unpenalized] = 0.0
    A = X.T @ X + alpha * np.diag(pen)
    return np.linalg.solve(A + 1e-9 * np.eye(X.shape[1]), X.T @ y)


def eb_effects(resid: np.ndarray, keys: list[str | None], sigma2: float) -> tuple[dict[str, tuple[float, int]], float]:
    groups: dict[str, list[int]] = defaultdict(list)
    for i, k in enumerate(keys):
        if k is not None:
            groups[k].append(i)
    if not groups:
        return {}, TAU2_FLOOR
    means = {k: float(resid[ix].mean()) for k, ix in groups.items()}
    ns = {k: len(ix) for k, ix in groups.items()}
    if len(groups) >= 2:
        m = np.array(list(means.values()))
        samp = np.mean([sigma2 / ns[k] for k in groups])
        tau2 = max(float(m.var(ddof=1) - samp), TAU2_FLOOR)
    else:
        tau2 = TAU2_FLOOR
    out = {k: (means[k] * ns[k] / (ns[k] + sigma2 / tau2), ns[k]) for k in groups}
    return out, tau2


def fit_stage(stage: str, rows: list[FeatureRow], y_days: np.ndarray, categories: list[str]) -> StageModel:
    y = np.log(np.maximum(np.asarray(y_days, dtype=float), 0.5))
    X = design(rows, categories)
    beta = ridge(X, y, n_unpenalized=len(categories))
    resid = y - X @ beta
    cats = np.array([r.category for r in rows])
    sigma2 = float(np.var(resid, ddof=X.shape[1])) if len(y) > X.shape[1] else float(np.var(resid))
    keys = [manuf_key(r.manufacturer, r.category) for r in rows]
    manuf, tau2 = eb_effects(resid, keys, sigma2)
    u = np.array([manuf[k][0] if k in manuf else 0.0 for k in keys])
    resid2 = resid - u
    sigma = {}
    n_cat = {}
    for c in categories:
        m = cats == c
        n_cat[c] = int(m.sum())
        if m.sum() >= 5:
            sigma[c] = float(np.sqrt(np.sum(resid2[m] ** 2) / max(m.sum() - 1, 1)))
    sigma_pooled = float(np.sqrt(np.mean(resid2**2)))
    num = np.array([[r.numeric()[k] for k in NUMERIC] for r in rows])
    ranges = {k: (float(num[:, j].min()), float(num[:, j].max())) for j, k in enumerate(NUMERIC)}
    return StageModel(stage=stage, categories=categories, beta=[float(b) for b in beta], sigma=sigma,
                      sigma_pooled=sigma_pooled, tau2=tau2, manuf=manuf, n_cat=n_cat, ranges=ranges,
                      n_train=len(rows))
