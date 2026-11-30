"""S6 Risk-Adjusted Award (T3.6.1, MD §7.6).

    For each bid b:
       inside   = S3.adjust_promise(quoted date, vendor_b)       (the vendor's track record)
       outside  = S2.forecast_lead_time(item, vendor_b)
       belief_b = S3.fuse_belief(inside, outside)                (for every item in the package)
       risk_b   = S4 simulation of the project with the package := belief_b  (common random numbers across bids)
       TRC_b    = price_b + E[L]_b + λ · CVaR90_b
    Recommend argmin TRC. P(best) = share of fresh scenarios where the bid has the lowest realized total cost.
    needs_human if P(best) < 0.7 or any bidder has INSUFFICIENT_DATA.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

import numpy as np

from ers.audit.log import audited
from ers.common import provenance as prov
from ers.common.confidence import make_confidence
from ers.common.config import get_settings
from ers.common.dates import to_offset
from ers.common.envelope import make_envelope
from ers.common.rng import derive_seed
from ers.common.templates import format_money, format_pct
from ers.pipeline.beliefs import COMMODITY, quote_belief
from ers.schema import (
    Activity,
    AwardRanking,
    AwardRecommendation,
    Bid,
    Envelope,
    Item,
    ItemBelief,
    Project,
)
from ers.specialists.reliability import service as S3
from ers.specialists.simulator.engine import durations_from_uniforms, forward, sample_uniforms_by_id
from ers.specialists.simulator.graph import build_graph

SPECIALIST = "award"
MODEL_NAME = "ers-award-trc"
MODEL_VERSION = "1.0"


@dataclass
class BidEval:
    bid: Bid
    beliefs: list[ItemBelief]
    loss: np.ndarray
    fresh_loss: np.ndarray
    p_on_time: float
    vendor_label: str
    vendor_summary: str
    vendor_bias: float
    vendor_items: int
    conf: float
    z_max: float


def _package_beliefs(bid: Bid, pkg_items: Sequence[Item], as_of: date, award_date: date, fm, rm, seed: int
                     ) -> tuple[list[ItemBelief], float, float]:
    lam = get_settings().copula.loadings
    out, confs, zs = [], [], []
    for it in pkg_items:
        sb, conf, z, _ = quote_belief(it, bid.vendor_id, as_of, fm, rm, source=bid.source,
                                      quoted_lead_time_days=bid.quoted_lead_time_days, quoted_date=bid.quoted_date,
                                      quoted_at=bid.quoted_at or as_of, order_date=award_date, seed=seed)
        out.append(ItemBelief(
            item_id=it.item_id, completed=[], remaining=[sb],
            correlation_factors={f"fac:{bid.vendor_id}": lam.get("factory", 0.0),
                                 f"cmdty:{COMMODITY.get(it.category, 'OTHER')}": lam.get("commodity", 0.0)},
            confidence=conf, provenance=list(sb.finish_date.offset.provenance[:6]) + [bid.source]))
        confs.append(conf)
        zs.append(z)
    return out, float(min(confs) if confs else 1.0), float(max(zs) if zs else 0.0)


def _losses(project: Project, beliefs: Sequence[ItemBelief], activities: Sequence[Activity], U: dict, n: int,
            seed: int) -> tuple[np.ndarray, np.ndarray]:
    g = build_graph(beliefs, activities, project.as_of)
    D = durations_from_uniforms(g, U, n, derive_seed(seed, "extra"))
    F, _ = forward(g, D, track=False)
    T = F[:, g.energization].astype(np.float64)
    target = to_offset(project.target_energization, project.as_of)
    return project.delay_cost_per_day * np.maximum(0.0, T - target), T <= target


def cvar90(x: np.ndarray) -> float:
    v = np.quantile(x, 0.9)
    return float(x[x >= v].mean())


@audited(SPECIALIST, "risk_adjusted_award")
def risk_adjusted_award(package: Mapping, bids: Sequence[Bid], project: Project, beliefs: Sequence[ItemBelief],
                        activities: Sequence[Activity], risk_aversion: float = 0.0, *, items: Sequence[Item],
                        forecaster, reliability, n_scenarios: int = 4000, seed: int = 0
                        ) -> Envelope[AwardRecommendation]:
    th = get_settings().thresholds
    if len(bids) < 1:
        raise ValueError("risk_adjusted_award needs at least one bid")
    pkg_ids = list(package["items"])
    by_id = {it.item_id: it for it in items}
    pkg_items = [by_id[i] for i in pkg_ids]
    award_date = date.fromisoformat(str(package.get("award_date"))) if package.get("award_date") else project.as_of
    others = [b for b in beliefs if b.item_id not in set(pkg_ids)]
    evals: list[BidEval] = []
    U = U_fresh = None
    for bid in sorted(bids, key=lambda b: b.bid_id):
        pb, conf, z = _package_beliefs(bid, pkg_items, project.as_of, award_date, forecaster, reliability, seed)
        all_b = others + pb
        if U is None:   # common random numbers: every bid sees the same uniforms (in-sample and fresh)
            g0 = build_graph(all_b, activities, project.as_of)
            U = sample_uniforms_by_id(g0, n_scenarios, derive_seed(seed, "award"))
            U_fresh = sample_uniforms_by_id(g0, n_scenarios, derive_seed(seed, "award-fresh"))
        loss, on_time = _losses(project, all_b, activities, U, n_scenarios, seed)
        fresh, _ = _losses(project, all_b, activities, U_fresh, n_scenarios, seed + 1)
        rel = S3.score_vendor(bid.vendor_id, reliability, as_of=project.as_of).result
        evals.append(BidEval(bid, pb, loss, fresh, float(on_time.mean()), rel.label, rel.summary, rel.bias_mean,
                             int(round(rel.n_eff)), conf, z))
    lam = float(risk_aversion)
    trc = {e.bid.bid_id: e.bid.price + e.loss.mean() + lam * cvar90(e.loss) for e in evals}
    # P(best) on fresh scenarios: lowest realized total cost (ties split)
    tot = np.stack([e.bid.price + e.fresh_loss for e in evals])
    best = tot.min(axis=0)
    winners = tot <= best + 1e-6
    share = winners / winners.sum(axis=0)
    p_best = {e.bid.bid_id: float(share[k].mean()) for k, e in enumerate(evals)}
    ranking = sorted((AwardRanking(bid_id=e.bid.bid_id, vendor_id=e.bid.vendor_id, price=e.bid.price,
                                   exp_delay_cost=float(e.loss.mean()), cvar90=cvar90(e.loss),
                                   trc=float(trc[e.bid.bid_id]), p_best=p_best[e.bid.bid_id], p_on_time=e.p_on_time,
                                   vendor_label=e.vendor_label) for e in evals), key=lambda r: (r.trc, r.bid_id))
    rec = ranking[0]
    ev_of = {e.bid.bid_id: e for e in evals}
    names = {v: reliability.name(v) for v in {e.bid.vendor_id for e in evals}}
    reasons = []
    w = ev_of[rec.bid_id]
    for r in ranking[1:]:
        o = ev_of[r.bid_id]
        dp = o.bid.price - w.bid.price
        dl = o.loss.mean() - w.loss.mean()
        if dp < 0:
            reasons.append(
                f"{names[o.bid.vendor_id]} is {format_money(-dp)} cheaper, but its promises have run "
                f"{format_pct(o.vendor_bias)} of the horizon late across {o.vendor_items} past items "
                f"({o.vendor_label}). Expected delay cost rises by {format_money(dl)}, so "
                f"{names[w.bid.vendor_id]} is {format_money(r.trc - rec.trc)} better overall "
                f"(P(best) = {rec.p_best:.2f}).")
        else:
            reasons.append(
                f"{names[w.bid.vendor_id]} is also {format_money(dp)} cheaper than {names[o.bid.vendor_id]} "
                f"and expected delay cost is {format_money(abs(dl))} {'lower' if dl >= 0 else 'higher'}; total "
                f"risk-adjusted cost advantage {format_money(r.trc - rec.trc)} (P(best) = {rec.p_best:.2f}).")
    reasons.append(w.vendor_summary)
    provs = [e.bid.source for e in evals]
    for e in evals:
        provs += [p for p in e.beliefs[0].provenance if p.source_type in ("DATASET_ROW", "MODEL")][:2]
    provs.append(prov.model(MODEL_NAME, MODEL_VERSION, seed, note=(
        f"TRC = price + E[L] + {lam:g}·CVaR90; N={n_scenarios} with common random numbers across bids; "
        f"P(best) on {n_scenarios} fresh scenarios")))
    out = AwardRecommendation(package_item_id=str(package.get("package_id", pkg_ids[0])),
                              recommended_bid_id=rec.bid_id, ranking=ranking, reasons=reasons,
                              risk_aversion=lam, provenance=provs)
    conf = make_confidence({"p_best": rec.p_best, "c_inputs": min(e.conf for e in evals)},
                           "P(best) of the recommended bid (fresh scenarios) · weakest bid-belief confidence")
    human = []
    if rec.p_best < th.award:
        human.append(f"P(best) = {rec.p_best:.2f} below {th.award}")
    thin = [names[e.bid.vendor_id] for e in evals if e.vendor_label == "INSUFFICIENT_DATA"]
    if thin:
        human.append(f"bidder(s) with insufficient history: {', '.join(thin)}")
    warnings = [f"{names[e.bid.vendor_id]}: quote disagrees with the reference class (z = {e.z_max:.1f})"
                for e in evals if e.z_max > th.reliability_disagreement_flag_z]
    return make_envelope(SPECIALIST, "risk_adjusted_award", project.as_of, out, conf, provs, 0.0,
                         extra_human_reasons=human, warnings=warnings, seed=seed)
