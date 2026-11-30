"""One-factor-per-type Gaussian copula (MD §7.4).

    Z_j = Σ_f λ_{j,f} · G_f + sqrt(1 − Σ_f λ²_{j,f}) · ε_j,   G_f, ε_j ~ N(0, 1) iid
    U_j = Φ(Z_j)   →   d_j = ppf_j(U_j)   (each duration keeps its own marginal)

Factors are named, e.g. "fac:ven_03_F1" (factory), "cmdty:GOES" (commodity), "log:TRANSPACIFIC" (logistics).
The generator uses this same function with its *true* loadings, so truth and model share a structure
but not parameters.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import numpy as np
from scipy import special

MAX_LOADING_SQ = 0.95


def factor_index(node_factors: Sequence[Mapping[str, float]]) -> list[str]:
    return sorted({f for nf in node_factors for f in nf})


def loading_matrix(node_factors: Sequence[Mapping[str, float]], factors: Sequence[str] | None = None
                   ) -> tuple[np.ndarray, list[str]]:
    """(n_nodes, n_factors) loadings; rows rescaled if Σλ² would reach 1."""
    fids = list(factors) if factors is not None else factor_index(node_factors)
    col = {f: i for i, f in enumerate(fids)}
    lam = np.zeros((len(node_factors), len(fids)))
    for j, nf in enumerate(node_factors):
        for f, v in nf.items():
            lam[j, col[f]] = v
    ss = (lam**2).sum(axis=1)
    over = ss > MAX_LOADING_SQ
    if over.any():
        lam[over] *= np.sqrt(MAX_LOADING_SQ / ss[over])[:, None]
    return lam, fids


def correlated_normals(n: int, node_factors: Sequence[Mapping[str, float]], rng: np.random.Generator,
                       independent: bool = False, dtype=np.float64) -> np.ndarray:
    """(n, n_nodes) standard normals with the copula's factor correlation."""
    m = len(node_factors)
    eps = rng.standard_normal((n, m))
    if independent or m == 0:
        return eps.astype(dtype, copy=False)
    lam, fids = loading_matrix(node_factors)
    if not fids:
        return eps.astype(dtype, copy=False)
    g = rng.standard_normal((n, len(fids)))
    idio = np.sqrt(1.0 - (lam**2).sum(axis=1))
    z = g @ lam.T + eps * idio[None, :]
    return z.astype(dtype, copy=False)


def correlated_uniforms(n: int, node_factors: Sequence[Mapping[str, float]], rng: np.random.Generator,
                        independent: bool = False, dtype=np.float64) -> np.ndarray:
    return special.ndtr(correlated_normals(n, node_factors, rng, independent)).astype(dtype, copy=False)


def implied_correlation(a: Mapping[str, float], b: Mapping[str, float]) -> float:
    """Correlation of the latent normals of two nodes: Σ_f λ_a,f λ_b,f."""
    return float(sum(v * b.get(f, 0.0) for f, v in a.items()))


def sample_uniforms(n_scen: int, node_factors: Sequence[Mapping[str, float]], rng: np.random.Generator,
                    independent: bool = False) -> np.ndarray:
    """U[n_scen, n_nodes] (T3.4.2 name): Z = G·Λᵀ + sqrt(1 − rowsum(Λ²))·ε, U = Φ(Z)."""
    return correlated_uniforms(n_scen, node_factors, rng, independent)
