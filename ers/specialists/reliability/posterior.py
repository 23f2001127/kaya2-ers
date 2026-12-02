"""Conjugate Normal-Inverse-Gamma slip model (T3.3.1, MD §7.3).

Per vendor, every resolved promise k gives horizon h_k = p_k − t_k (> 0) and slip e_k = A_k − p_k. The model is

    e_k = b · h_k + σ · sqrt(h_k) · ε_k     ⇔     z_k = b · x_k + σ · ε_k,   z = e/√h,  x = √h

a weighted regression through the origin. Prior σ² ~ InvGamma(a0, b0), b | σ² ~ N(m0, σ²/κ0). Each item's promises
are correlated, so each promise gets weight w_k = 1 / (#promises on that item): every item counts once.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import asdict, dataclass

import numpy as np
from scipy import stats


@dataclass(frozen=True)
class Prior:
    m0: float
    kappa0: float
    a0: float
    b0: float


@dataclass(frozen=True)
class Posterior:
    """Sufficient statistics of the NIG posterior. Updating is O(1) per observation."""

    Lambda: float
    m: float
    a: float
    b: float
    prior: Prior
    n_obs: int = 0
    n_eff: float = 0.0
    # running sums (so further updates stay exact and O(1))
    swxx: float = 0.0
    swxz: float = 0.0
    swzz: float = 0.0
    sw: float = 0.0

    def to_dict(self) -> dict[str, float]:
        d = {"m": self.m, "Lambda": self.Lambda, "a": self.a, "b": self.b, "n_obs": float(self.n_obs),
             "n_eff": self.n_eff, "swxx": self.swxx, "swxz": self.swxz, "swzz": self.swzz, "sw": self.sw}
        d.update({f"{k}": float(v) for k, v in asdict(self.prior).items()})
        return d

    @classmethod
    def from_dict(cls, d: dict[str, float]) -> Posterior:
        prior = Prior(m0=d["m0"], kappa0=d["kappa0"], a0=d["a0"], b0=d["b0"])
        return cls(Lambda=d["Lambda"], m=d["m"], a=d["a"], b=d["b"], prior=prior, n_obs=int(d["n_obs"]),
                   n_eff=d["n_eff"], swxx=d["swxx"], swxz=d["swxz"], swzz=d["swzz"], sw=d["sw"])


def transform(horizon: np.ndarray, slip: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    h = np.maximum(np.asarray(horizon, dtype=float), 1.0)
    x = np.sqrt(h)
    return x, np.asarray(slip, dtype=float) / x


def item_weights(item_ids: Iterable[str]) -> np.ndarray:
    ids = np.asarray(list(item_ids), dtype=object)
    if ids.size == 0:
        return np.zeros(0)
    _, inv, counts = np.unique(ids.astype(str), return_inverse=True, return_counts=True)
    return 1.0 / counts[inv]


def raw_bias(x: np.ndarray, z: np.ndarray, w: np.ndarray) -> tuple[float, float, float]:
    """Weighted least squares through the origin: (b̂, its sampling variance, σ̂²)."""
    sxx = float(np.sum(w * x * x))
    if sxx <= 0:
        return 0.0, np.inf, 1.0
    b = float(np.sum(w * x * z) / sxx)
    sw = float(np.sum(w))
    resid = z - b * x
    s2 = float(np.sum(w * resid**2) / max(sw - 1.0, 1.0)) if sw > 1 else 1.0
    return b, s2 / sxx, s2


def empirical_prior(per_vendor: list[tuple[float, float, float, float]], a0: float, b0: float,
                    kappa0_default: float, min_vendors: int = 4) -> Prior:
    """Empirical-Bayes prior from vendors' raw estimates [(b̂, var(b̂), σ̂², n_eff)] (MD §7.3: m0 = b̄_cat).

    m0 is the precision-free mean of the b̂ of vendors with n_eff ≥ 3 (vendors are the units).
    κ0 by method of moments: τ² = var(b̂) − mean(var(b̂)), κ0 = mean(σ̂²)/τ², clipped to [1, 2000];
    the configured default is used when fewer than `min_vendors` vendors qualify.
    """
    ok = [r for r in per_vendor if r[3] >= 3 and np.isfinite(r[1])]
    if not ok:
        return Prior(m0=0.0, kappa0=kappa0_default, a0=a0, b0=b0)
    bs = np.array([r[0] for r in ok])
    m0 = float(bs.mean())
    kappa0 = kappa0_default
    if len(ok) >= min_vendors:
        tau2 = float(bs.var(ddof=1) - np.mean([r[1] for r in ok]))
        s2 = float(np.mean([r[2] for r in ok]))
        tau2 = max(tau2, 1e-4)
        kappa0 = float(np.clip(s2 / tau2, 1.0, 2000.0))
    return Prior(m0=m0, kappa0=kappa0, a0=a0, b0=b0)


def update(prior: Prior | Posterior, x: np.ndarray, z: np.ndarray, w: np.ndarray) -> Posterior:
    """Posterior after weighted observations. Accepts a prior or an earlier posterior (sequential = batch)."""
    x, z, w = (np.asarray(v, dtype=float) for v in (x, z, w))
    if isinstance(prior, Posterior):
        base, pr = prior, prior.prior
        swxx, swxz, swzz, sw = base.swxx, base.swxz, base.swzz, base.sw
        n_obs, n_eff = base.n_obs, base.n_eff
    else:
        pr = prior
        swxx = swxz = swzz = sw = 0.0
        n_obs, n_eff = 0, 0.0
    swxx += float(np.sum(w * x * x))
    swxz += float(np.sum(w * x * z))
    swzz += float(np.sum(w * z * z))
    sw += float(np.sum(w))
    Lam = pr.kappa0 + swxx
    m = (pr.kappa0 * pr.m0 + swxz) / Lam
    a = pr.a0 + sw / 2.0
    b = pr.b0 + 0.5 * (swzz + pr.kappa0 * pr.m0**2 - Lam * m * m)
    b = max(b, 1e-9)
    return Posterior(Lambda=Lam, m=m, a=a, b=b, prior=pr, n_obs=n_obs + int(x.size), n_eff=n_eff + float(w.sum()),
                     swxx=swxx, swxz=swxz, swzz=swzz, sw=sw)


def prior_posterior(prior: Prior) -> Posterior:
    return Posterior(Lambda=prior.kappa0, m=prior.m0, a=prior.a0, b=prior.b0, prior=prior)


def bias_posterior(post: Posterior):
    """Marginal posterior of b: Student-t(df = 2a, loc = m, scale² = b / (a Λ))."""
    return stats.t(df=2 * post.a, loc=post.m, scale=float(np.sqrt(post.b / (post.a * post.Lambda))))


def bias_sd(post: Posterior) -> float:
    return float(bias_posterior(post).std())


def sigma_mean(post: Posterior) -> float:
    """sqrt(E[σ²]) = sqrt(b / (a − 1)) for a > 1."""
    return float(np.sqrt(post.b / max(post.a - 1.0, 1e-6)))


def predictive_slip(post: Posterior, h: float):
    """Slip of a live promise with horizon h: Student-t(df = 2a, loc = h·m, scale² = (b/a)·h·(1 + h/Λ))."""
    h = max(float(h), 1.0)
    scale = float(np.sqrt((post.b / post.a) * h * (1.0 + h / post.Lambda)))
    return stats.t(df=2 * post.a, loc=h * post.m, scale=scale)
