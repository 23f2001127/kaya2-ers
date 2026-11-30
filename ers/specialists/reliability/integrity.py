"""Promise Integrity Score and labels (T3.3.2, MD §7.3)."""

from __future__ import annotations

from ers.common.templates import format_pct
from ers.specialists.reliability.posterior import Posterior, bias_posterior


def integrity(post: Posterior, tol: float = 0.05) -> tuple[float, float, float]:
    """(PIS = P(|b| ≤ tol), P(b > tol), P(b < −tol))."""
    t = bias_posterior(post)
    p_opt = float(t.sf(tol))
    p_pad = float(t.cdf(-tol))
    pis = float(max(0.0, 1.0 - p_opt - p_pad))
    return pis, p_opt, p_pad


def label(n_eff: float, pis: float, p_opt: float, p_pad: float, min_obs: float = 3) -> str:
    if n_eff < min_obs:
        return "INSUFFICIENT_DATA"
    if p_opt >= 0.8:
        return "OPTIMISTIC"
    if p_pad >= 0.8:
        return "PADDED"
    if pis >= 0.6:
        return "RELIABLE"
    return "UNCERTAIN"


def summary_sentence(name: str, lab: str, bias_mean: float, ci: tuple[float, float], n_items: float,
                     momentum_sentence: str | None = None) -> str:
    """Templated, from numbers only."""
    n = int(round(n_items))
    if lab == "INSUFFICIENT_DATA":
        s = (f"{name} has only {n} resolved item(s) on record; its reliability falls back to the category "
             f"average (bias {format_pct(bias_mean)} of horizon).")
    elif lab == "OPTIMISTIC":
        s = (f"{name}'s promises run {format_pct(bias_mean)} of the remaining horizon late on average "
             f"(90% CI {format_pct(ci[0])} to {format_pct(ci[1])}, {n} past items): treat its dates as optimistic.")
    elif lab == "PADDED":
        s = (f"{name} pads its dates: deliveries land {format_pct(-bias_mean)} of the horizon early on average "
             f"(90% CI {format_pct(-ci[1])} to {format_pct(-ci[0])}, {n} past items).")
    elif lab == "RELIABLE":
        s = (f"{name}'s promises are well calibrated: average bias {format_pct(bias_mean)} of horizon "
             f"(90% CI {format_pct(ci[0])} to {format_pct(ci[1])}, {n} past items).")
    else:
        s = (f"{name}'s bias is uncertain: {format_pct(bias_mean)} of horizon "
             f"(90% CI {format_pct(ci[0])} to {format_pct(ci[1])}, {n} past items).")
    if momentum_sentence:
        s += " " + momentum_sentence
    return s
