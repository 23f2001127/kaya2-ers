"""S3 Promise Reliability Scorer: service functions (T3.3.5, MD §7.3).

    score_vendor(vendor_id, history)                     → Envelope[VendorReliability]
    adjust_promise(promise_event, history, as_of)        → Envelope[DateDistribution]
    fuse_belief(promise_dist, reference_dist, stage)     → Envelope[StageBelief]
    update_with_actual(vendor_id, promise_event_id, ...) → Envelope[VendorReliability]   (idempotent)
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
from scipy import special

from ers.audit.log import audited
from ers.common import provenance as prov
from ers.common.confidence import make_confidence
from ers.common.config import get_settings
from ers.common.dist import Dist
from ers.common.envelope import make_envelope
from ers.schema import (
    DateDistribution,
    DurationDistribution,
    Envelope,
    PromiseEvent,
    Provenance,
    Stage,
    StageBelief,
    VendorReliability,
)
from ers.specialists.reliability import posterior as P
from ers.specialists.reliability.fuse import agreement_factor, fuse
from ers.specialists.reliability.integrity import integrity, label, summary_sentence
from ers.specialists.reliability.model import ReliabilityModel, fit_history
from ers.specialists.reliability.momentum import momentum_sentence
from ers.state.repo import Repo

SPECIALIST = "reliability"
MODEL_NAME = "ers-reliability-nig"
MODEL_VERSION = "1.0"
_MEM: dict[str, Repo] = {}


def _repo(repo: Repo | None) -> Repo:
    if repo is not None:
        return repo
    if "mem" not in _MEM:
        _MEM["mem"] = Repo(":memory:")
    return _MEM["mem"]


def _model(history: str | Path | ReliabilityModel) -> ReliabilityModel:
    return history if isinstance(history, ReliabilityModel) else fit_history(history)


def _stored_posterior(repo: Repo | None, project_id: str | None, vendor_id: str) -> P.Posterior | None:
    if repo is None or project_id is None:
        return None
    d = repo.get("vendor_posteriors", project_id, vendor_id)
    return P.Posterior.from_dict(d["posterior"]) if d else None


def _current_posterior(m: ReliabilityModel, vendor_id: str, repo: Repo | None, project_id: str | None
                       ) -> P.Posterior:
    return _stored_posterior(repo, project_id, vendor_id) or m.posterior(vendor_id)


def _reliability(m: ReliabilityModel, vendor_id: str, post: P.Posterior) -> VendorReliability:
    cfg = get_settings().reliability
    t = P.bias_posterior(post)
    lo, hi = (float(v) for v in t.ppf([0.05, 0.95]))
    pis, p_opt, p_pad = integrity(post, cfg.tol)
    lab = label(post.n_eff, pis, p_opt, p_pad, cfg.min_obs)
    mom = m.momenta.get(vendor_id) or VendorReliability.model_fields["momentum"].default_factory()
    name = m.name(vendor_id)
    n_items = len(set(m.vendors[vendor_id].item_ids)) if vendor_id in m.vendors else 0
    summary = summary_sentence(name, lab, post.m, (lo, hi), post.n_eff, momentum_sentence(name, mom, n_items))
    d = m.vendors.get(vendor_id)
    provs: list[Provenance] = []
    if d is not None:
        provs.append(prov.row(m.source, d.rows.tolist(), note=f"{post.n_obs} resolved promises on {n_items} items"))
    provs.append(prov.model(MODEL_NAME, MODEL_VERSION, note=(
        f"NIG posterior m={post.m:.4f}, Λ={post.Lambda:.1f}, a={post.a:.2f}, b={post.b:.2f}; prior m0="
        f"{post.prior.m0:.4f}, κ0={post.prior.kappa0:.1f} (empirical Bayes over the category); fit {m.fit_id}")))
    return VendorReliability(
        vendor_id=vendor_id, n_obs=post.n_obs, n_eff=post.n_eff, bias_mean=post.m, bias_ci90=(lo, hi),
        bias_sd=float(t.std()), sigma_mean=P.sigma_mean(post), pis=pis, p_optimistic=p_opt, p_padded=p_pad,
        label=lab, momentum=mom, posterior={k: float(v) for k, v in post.to_dict().items()}, summary=summary,
        provenance=provs,
    )


def _vendor_confidence(post: P.Posterior, z: float | None = None):
    sd = P.bias_sd(post)
    comps = {"c_n": min(1.0, post.n_eff / 10.0), "c_width": 1.0 / (1.0 + sd / 0.05)}
    th = get_settings().thresholds
    if z is not None:
        comps["c_agree"] = agreement_factor(z, th.reliability_disagreement_flag_z, th.reliability_disagreement_human_z)
    basis = "c_n = min(1, n_eff/10) · c_width = 1/(1 + sd(b)/0.05)" + (" · c_agree(z)" if z is not None else "")
    return make_confidence(comps, basis)


@audited(SPECIALIST, "score_vendor")
def score_vendor(vendor_id: str, history: str | Path | ReliabilityModel, *, as_of: date | None = None,
                 repo: Repo | None = None, project_id: str | None = None) -> Envelope[VendorReliability]:
    m = _model(history)
    post = _current_posterior(m, vendor_id, repo, project_id)
    rel = _reliability(m, vendor_id, post)
    conf = _vendor_confidence(post)
    reasons = []
    warnings = []
    if rel.label == "INSUFFICIENT_DATA":
        reasons.append(f"{m.name(vendor_id)} has fewer than {get_settings().reliability.min_obs} resolved items")
    if vendor_id not in m.vendors:
        warnings.append(f"{vendor_id} has no resolved promises in {m.source}; category prior used")
    return make_envelope(SPECIALIST, "score_vendor", as_of or m.last_date or date.today(), rel, conf, rel.provenance,
                         get_settings().thresholds.reliability, extra_human_reasons=reasons, warnings=warnings,
                         model_version=m.fit_id)


def promise_offset(post: P.Posterior, stated_at: date, promised: date, as_of: date,
                   happened: bool = False) -> Dist:
    """Milestone date as days after `as_of`: (p − as_of) + slip, slip ~ predictive Student-t.

    A milestone that has not happened yet cannot land before as_of, so the distribution is truncated at 0
    (conditional, not floored), via the inverse-CDF on [F(0), 1].
    """
    h = max((promised - stated_at).days, 1)
    loc = (promised - as_of).days + h * post.m
    scale = float(np.sqrt((post.b / post.a) * h * (1.0 + h / post.Lambda)))
    df = 2 * post.a
    params = {"df": float(df), "loc": float(loc), "scale": float(scale)}
    if happened:
        return Dist("student_t", params, lower_bound=-1e9)
    f0 = float(special.stdtr(df, (0.0 - loc) / scale))
    if f0 < 1e-3:
        return Dist("student_t", params, lower_bound=0.0)
    return Dist("student_t", params, lower_bound=-1e9, _u_range=(min(f0, 1 - 1e-6), 1.0))


@audited(SPECIALIST, "adjust_promise")
def adjust_promise(promise_event: PromiseEvent, history: str | Path | ReliabilityModel, *, as_of: date,
                   repo: Repo | None = None, project_id: str | None = None) -> Envelope[DateDistribution]:
    m = _model(history)
    ev = promise_event
    if ev.promised_date is None or ev.vendor_id is None:
        raise ValueError(f"{ev.event_id}: adjust_promise needs a resolved promised_date and a vendor")
    post = _current_posterior(m, ev.vendor_id, repo, project_id)
    off = promise_offset(post, ev.stated_at, ev.promised_date, as_of)
    rel = _reliability(m, ev.vendor_id, post)
    provs = list(ev.provenance) + rel.provenance
    h = (ev.promised_date - ev.stated_at).days
    provs.append(prov.model(MODEL_NAME, MODEL_VERSION, note=(
        f"slip ~ t(df={2 * post.a:.1f}, loc={h}·{post.m:.4f}, scale²=(b/a)·h·(1+h/Λ)); horizon {h} d; "
        f"truncated at as_of")))
    dd = DateDistribution(anchor=as_of, offset=off.to_schema(provs))
    conf = _vendor_confidence(post)
    warnings, reasons = [], []
    if "CONDITIONAL" in ev.flags:
        warnings.append("conditional promise: the stated condition is not modelled")
    if "RETRACTION" in ev.flags:
        reasons.append("promise was retracted; do not use it as evidence")
    if rel.label == "INSUFFICIENT_DATA":
        reasons.append(f"{m.name(ev.vendor_id)} has too little history to adjust its promise")
    return make_envelope(SPECIALIST, "adjust_promise", as_of, dd, conf, provs, get_settings().thresholds.reliability,
                         extra_human_reasons=reasons, warnings=warnings, model_version=m.fit_id)


def _as_offset(d: DateDistribution | DurationDistribution, anchor: date) -> Dist:
    if isinstance(d, DateDistribution):
        base = Dist.of(d.offset)
        shift = (d.anchor - anchor).days
        if shift == 0:
            return base
        q = {k: v + shift for k, v in base.quantiles().items()}
        return Dist("quantile_table", quantiles=q, lower_bound=min(base.lower_bound + shift, 0.0))
    return Dist.of(d)


@audited(SPECIALIST, "fuse_belief")
def fuse_belief(promise_dist: DateDistribution, reference_dist: DurationDistribution | DateDistribution, *,
                stage: Stage = Stage.ON_SITE, vendor_confidence: float | None = None) -> Envelope[StageBelief]:
    """Fuse the inside view (promise) with the outside view (reference class), both as days after the anchor."""
    th = get_settings().thresholds
    anchor = promise_dist.anchor
    inside, outside = _as_offset(promise_dist, anchor), _as_offset(reference_dist, anchor)
    fused, z, w = fuse(inside, outside)
    in_provs = list(promise_dist.offset.provenance)
    out_provs = list(reference_dist.offset.provenance if isinstance(reference_dist, DateDistribution)
                     else reference_dist.provenance)
    provs = in_provs[:6] + out_provs[:6] + [prov.model("ers-fuse-vincentization", "1.0", note=(
        f"Q = {w:.2f}·Q_inside + {1 - w:.2f}·Q_outside; disagreement z = {z:.2f}"))]
    belief = StageBelief(stage=stage, finish_date=DateDistribution(anchor=anchor, offset=fused.to_schema(provs)),
                         sources=["FUSED"], disagreement_z=z)
    comps = {"c_agree": agreement_factor(z, th.reliability_disagreement_flag_z, th.reliability_disagreement_human_z)}
    if vendor_confidence is not None:
        comps["c_vendor"] = vendor_confidence
    conf = make_confidence(comps, "c_agree from |median_in − median_out| / sqrt(Var_in + Var_out)"
                           + (" · vendor confidence" if vendor_confidence is not None else ""))
    warnings, reasons = [], []
    if z > th.reliability_disagreement_flag_z:
        warnings.append(f"CONFLICT: vendor promise inconsistent with reference class (z = {z:.1f})")
    if z > th.reliability_disagreement_human_z:
        reasons.append(f"inside and outside views disagree strongly (z = {z:.1f} > {th.reliability_disagreement_human_z})")
    return make_envelope(SPECIALIST, "fuse_belief", anchor, belief, conf, provs, th.reliability,
                         extra_human_reasons=reasons, warnings=warnings)


@audited(SPECIALIST, "update_with_actual")
def update_with_actual(vendor_id: str, promise_event_id: str, actual_date: date, *, promise: PromiseEvent,
                       history: str | Path | ReliabilityModel, item_promise_count: int = 1,
                       repo: Repo | None = None, project_id: str = "default") -> Envelope[VendorReliability]:
    """Online O(1) update with one resolved promise, weighted 1/item_promise_count. Idempotent on the event id."""
    m = _model(history)
    r = _repo(repo)
    post = _current_posterior(m, vendor_id, r, project_id)
    warnings = []
    if promise.promised_date is None:
        raise ValueError(f"{promise_event_id}: no promised date to resolve")
    h = (promise.promised_date - promise.stated_at).days
    if h <= 0:
        warnings.append(f"{promise_event_id}: non-positive horizon, ignored")
    elif r.once(f"s3:actual:{promise_event_id}", project_id, note=vendor_id):
        x, z = P.transform(np.array([h]), np.array([(actual_date - promise.promised_date).days]))
        post = P.update(post, x, z, np.array([1.0 / max(item_promise_count, 1)]))
        r.put("vendor_posteriors", project_id, vendor_id, {"vendor_id": vendor_id, "posterior": post.to_dict()})
    else:
        warnings.append(f"{promise_event_id} already applied; posterior unchanged")
    rel = _reliability(m, vendor_id, post)
    rel.provenance.append(prov.doc(promise.doc_id, span=promise.quote_span, quote=promise.raw_quote[:200],
                                   note=f"resolved: actual {actual_date.isoformat()}"))
    return make_envelope(SPECIALIST, "update_with_actual", actual_date, rel, _vendor_confidence(post),
                         rel.provenance, get_settings().thresholds.reliability, warnings=warnings,
                         model_version=m.fit_id)
