from datetime import date, timedelta

import numpy as np
import pytest
from scipy import stats

from ers.common import provenance as prov
from ers.common.dist import Dist, from_lognormal
from ers.common.io import read_json
from ers.schema import Confidence, LinkResult, PromiseEvent
from ers.specialists.reliability import posterior as P
from ers.specialists.reliability import service as S
from ers.specialists.reliability.fuse import fuse
from ers.specialists.reliability.model import fit_history
from ers.specialists.reliability.momentum import momentum
from ers.state.repo import Repo


def _toy(n=25, b=0.12, sigma=1.1, seed=0):
    rng = np.random.default_rng(seed)
    h = rng.uniform(20, 400, n)
    e = b * h + sigma * np.sqrt(h) * rng.standard_normal(n)
    items = [f"i{k // 3}" for k in range(n)]
    return h, e, items


def test_posterior_matches_grid():
    h, e, items = _toy()
    x, z = P.transform(h, e)
    w = P.item_weights(items)
    prior = P.Prior(m0=0.05, kappa0=30.0, a0=2.0, b0=1.0)
    post = P.update(prior, x, z, w)
    # brute-force grid over (b, s2)
    bs = np.linspace(-0.2, 0.45, 801)
    s2s = np.linspace(0.05, 6.0, 900)
    B, S2 = np.meshgrid(bs, s2s, indexing="ij")
    logp = stats.invgamma.logpdf(S2, prior.a0, scale=prior.b0)
    logp += stats.norm.logpdf(B, prior.m0, np.sqrt(S2 / prior.kappa0))
    for xi, zi, wi in zip(x, z, w, strict=True):
        logp += wi * (-0.5 * np.log(2 * np.pi * S2) - 0.5 * (zi - B * xi) ** 2 / S2)
    p = np.exp(logp - logp.max())
    p /= p.sum()
    pb = p.sum(axis=1)
    mean_b = float((pb * bs).sum())
    sd_b = float(np.sqrt((pb * (bs - mean_b) ** 2).sum()))
    t = P.bias_posterior(post)
    assert abs(mean_b - post.m) < 1e-2 * max(1, abs(post.m))
    assert abs(sd_b - t.std()) < 1e-2


def test_sequential_equals_batch():
    h, e, items = _toy(n=12)
    x, z = P.transform(h, e)
    w = P.item_weights(items)
    prior = P.Prior(0.0, 10.0, 2.0, 1.0)
    batch = P.update(prior, x, z, w)
    seq = P.prior_posterior(prior)
    seq = P.update(prior, x[:1], z[:1], w[:1])
    for k in range(1, len(x)):
        seq = P.update(seq, x[k:k + 1], z[k:k + 1], w[k:k + 1])
    assert seq.m == pytest.approx(batch.m) and seq.b == pytest.approx(batch.b)
    assert seq.Lambda == pytest.approx(batch.Lambda) and seq.a == pytest.approx(batch.a)


def test_momentum_detects_consistent_slips():
    keys = ["A"] * 8 + ["B"] * 8
    stated = list(range(0, 80, 10)) * 2
    promised = [100 + 6 * k for k in range(8)] + [200 + 5 * k for k in range(8)]
    m = momentum(np.array(keys), np.array(stated), np.array(promised))
    assert m.n_revisions == 14 and m.max_consecutive_slips == 7
    assert m.mean_normalized_revision > 0 and m.p_slip_after_slip > 0.85


@pytest.fixture(scope="module")
def model7(world7):
    return fit_history(world7)


@pytest.fixture(scope="module")
def truth7(world7):
    return {v["vendor_id"]: v for v in read_json(world7 / "_truth" / "vendors.json", allow_truth=True)}


def test_bias_recovery_and_labels(model7, truth7):
    xs, ys = [], []
    for vid, t in truth7.items():
        r = S.score_vendor(vid, model7).result
        if r.n_eff >= 8:
            xs.append(t["bias"])
            ys.append(r.bias_mean)
        if t["archetype"] == "padder" and r.n_eff >= 8:
            assert r.label == "PADDED", r.summary
        if t["archetype"] == "strong_optimist" and r.n_eff >= 8:
            assert r.label == "OPTIMISTIC", r.summary
    assert len(xs) >= 5
    assert np.corrcoef(xs, ys)[0, 1] >= 0.8


def _event(vendor="ven_a", stated=date(2026, 11, 1), promised=date(2027, 6, 1), eid="evt_t1") -> PromiseEvent:
    return PromiseEvent(
        event_id=eid, doc_id="doc_x", item_id="TX-A-01", vendor_id=vendor, stage="ON_SITE", promised_date=promised,
        stated_at=stated, horizon_days=(promised - stated).days, date_resolution="EXPLICIT",
        raw_quote="delivery on site 1 June 2027", quote_span=(0, 28), link=LinkResult(link_confidence=1.0),
        confidence=Confidence(score=1.0, basis="test"), provenance=[prov.doc("doc_x", span=(0, 28))])


def test_adjust_promise_shifts_optimist_later_and_truncates(model7, truth7):
    opt = max(truth7.values(), key=lambda v: v["bias"] if v["history_weight"] > 0.1 else -1)["vendor_id"]
    as_of = date(2026, 12, 1)
    env = S.adjust_promise(_event(opt), model7, as_of=as_of)
    q = env.result.quantile_dates()
    assert q["p50"] > date(2027, 6, 1)  # optimistic vendor: lands after its promise
    assert env.provenance and env.result.offset.provenance
    # a promise that is nearly due: no mass before as_of
    env2 = S.adjust_promise(_event(opt, stated=date(2026, 6, 1), promised=date(2026, 12, 3)), model7, as_of=as_of)
    assert env2.result.offset.quantiles["p05"] >= 0


def test_fusion_weights_and_disagreement():
    tight = Dist.of(from_lognormal(np.log(100), 0.05, [prov.input_ref("a")]))
    wide = Dist.of(from_lognormal(np.log(110), 0.30, [prov.input_ref("b")]))
    fused, z, w = fuse(tight, wide)
    assert w > 0.9 and abs(fused.ppf(0.5)[()] - 100) < abs(fused.ppf(0.5)[()] - 110)
    as_of = date(2026, 12, 1)
    from ers.schema import DateDistribution
    inside = DateDistribution(anchor=as_of, offset=from_lognormal(np.log(100), 0.05, [prov.input_ref("in")]))
    far = from_lognormal(np.log(300), 0.05, [prov.input_ref("out")])
    env = S.fuse_belief(inside, far)
    assert env.result.disagreement_z > 3 and env.needs_human
    near = from_lognormal(np.log(102), 0.2, [prov.input_ref("out")])
    env = S.fuse_belief(inside, near)
    assert env.result.disagreement_z < 2 and not env.needs_human


def test_update_with_actual_is_idempotent(model7):
    repo = Repo(":memory:")
    vid = next(iter(model7.vendors))
    ev = _event(vid, stated=date(2026, 1, 1), promised=date(2026, 6, 1), eid="evt_once")
    a = S.update_with_actual(vid, ev.event_id, date(2026, 6, 1) + timedelta(days=40), promise=ev, history=model7,
                             repo=repo, project_id="p")
    b = S.update_with_actual(vid, ev.event_id, date(2026, 6, 1) + timedelta(days=40), promise=ev, history=model7,
                             repo=repo, project_id="p")
    assert a.result.n_obs == b.result.n_obs == model7.posterior(vid).n_obs + 1
    assert a.result.bias_mean == b.result.bias_mean
    assert any("already applied" in w for w in b.warnings)
    # the stored posterior is what score_vendor now reports
    s = S.score_vendor(vid, model7, repo=repo, project_id="p")
    assert s.result.n_obs == a.result.n_obs
