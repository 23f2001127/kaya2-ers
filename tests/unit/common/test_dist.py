import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from scipy import stats

from ers.common import dist as D
from ers.common.provenance import model as prov_model
from ers.schema import QUANTILE_KEYS, DurationDistribution

PROV = [prov_model("test", "0", seed=0)]
U = np.linspace(0.001, 0.999, 999)


def test_lognormal_ppf_matches_scipy():
    dd = D.from_lognormal(mu=np.log(200.0), sigma=0.3, provenance=PROV)
    d = D.Dist.of(dd)
    ref = stats.lognorm(s=0.3, scale=200.0)
    np.testing.assert_allclose(d.ppf(U), ref.ppf(U), rtol=1e-9)
    np.testing.assert_allclose(d.cdf(ref.ppf(U)), U, atol=1e-9)
    assert dd.mean == pytest.approx(ref.mean())
    assert dd.std == pytest.approx(ref.std())
    assert dd.quantiles["p50"] == pytest.approx(200.0)


def test_shifted_lognormal_and_point():
    dd = D.from_shifted_lognormal(mu=np.log(10), sigma=0.5, shift=5, provenance=PROV)
    assert dd.quantiles["p50"] == pytest.approx(15.0)
    p = D.point(7.0, PROV)
    d = D.Dist.of(p)
    assert np.all(d.ppf(U) == 7.0)
    assert d.cdf(np.array([6.9, 7.0, 7.1])).tolist() == [0.0, 1.0, 1.0]
    assert p.std == 0.0


def test_student_t_floored_at_lower_bound():
    dd = D.from_student_t(df=5, loc=10, scale=20, provenance=PROV, lower_bound=0.0)
    x = D.Dist.of(dd).sample(20_000, np.random.default_rng(1))
    assert x.min() >= 0.0
    assert dd.quantiles["p50"] == pytest.approx(10.0)
    ref = stats.t(df=5, loc=10, scale=20)
    assert dd.quantiles["p90"] == pytest.approx(ref.ppf(0.9))


def test_quantile_table_round_trip_and_tails():
    q = {"p05": 100, "p10": 110, "p25": 130, "p50": 150, "p75": 180, "p80": 190, "p90": 215, "p95": 240}
    dd = D.from_quantiles(q, PROV)
    d = D.Dist.of(dd)
    for k in QUANTILE_KEYS:
        assert d.ppf(np.array([D.QUANTILE_LEVELS[k]]))[0] == pytest.approx(q[k])
    # tails extend monotonically beyond the table, staying positive
    lo, hi = d.ppf(np.array([0.001, 0.999]))
    assert 0 < lo < 100 and hi > 240
    # cdf inverts ppf inside the table
    np.testing.assert_allclose(d.cdf(d.ppf(U)), U, atol=2e-3)
    assert 150 < dd.mean < 175


def test_quantile_table_reproduces_lognormal():
    base = D.from_lognormal(np.log(300), 0.25, PROV)
    tab = D.from_quantiles(base.quantiles, PROV)
    assert tab.mean == pytest.approx(base.mean, rel=0.01)
    assert tab.std == pytest.approx(base.std, rel=0.05)


def test_truncation_lognormal_matches_analytic():
    mu, s, e = np.log(100.0), 0.4, 120.0
    dd = D.from_lognormal(mu, s, PROV)
    rem = D.Dist.of(dd).truncate_below(e)
    # E[Y | Y > e] for a lognormal
    ref = stats.lognorm(s=s, scale=np.exp(mu))
    num = np.exp(mu + s**2 / 2) * stats.norm.cdf((mu + s**2 - np.log(e)) / s)
    cond_mean = num / ref.sf(e)
    assert rem.mean() + e == pytest.approx(cond_mean, rel=2e-3)
    x = rem.sample(50_000, np.random.default_rng(0))
    assert x.min() >= 0 and abs(x.mean() + e - cond_mean) / cond_mean < 0.01
    # schema round-trip of the truncated remainder
    out = rem.to_schema(PROV)
    assert isinstance(out, DurationDistribution) and out.quantiles["p05"] >= 0


def test_truncation_point_and_beyond_support():
    rem = D.Dist.of(D.point(30, PROV)).truncate_below(10)
    assert rem.ppf(np.array([0.5]))[0] == pytest.approx(20)
    rem2 = D.Dist.of(D.point(30, PROV)).truncate_below(40)
    assert rem2.ppf(np.array([0.5]))[0] == pytest.approx(0)
    # far beyond a lognormal's bulk: remaining stays finite and non-negative
    rem3 = D.Dist.of(D.from_lognormal(np.log(10), 0.1, PROV)).truncate_below(100)
    v = rem3.ppf(U)
    assert np.all(np.isfinite(v)) and np.all(v >= 0)


def test_from_samples():
    x = np.random.default_rng(3).lognormal(np.log(50), 0.3, 40_000)
    dd = D.from_samples(x, PROV)
    assert dd.family == "quantile_table"
    assert dd.quantiles["p50"] == pytest.approx(50, rel=0.02)
    assert dd.mean == pytest.approx(x.mean(), rel=1e-6)


def test_sampling_is_deterministic():
    d = D.Dist.of(D.from_lognormal(np.log(40), 0.3, PROV))
    a = d.sample(100, np.random.default_rng(42))
    b = d.sample(100, np.random.default_rng(42))
    assert np.array_equal(a, b)


@settings(max_examples=60, deadline=None)
@given(
    st.lists(st.floats(0.0, 500.0, allow_nan=False), min_size=8, max_size=8),
    st.lists(st.floats(0.0005, 0.9995), min_size=2, max_size=30),
)
def test_quantile_table_ppf_monotone(raw, us):
    vals = sorted(raw)
    q = dict(zip(QUANTILE_KEYS, vals, strict=True))
    d = D.Dist.of(D.from_quantiles(q, PROV))
    u = np.sort(np.array(us))
    x = d.ppf(u)
    assert np.all(np.diff(x) >= -1e-9)
    assert np.all(x >= 0)


@settings(max_examples=40, deadline=None)
@given(st.floats(0.5, 7.0), st.floats(0.01, 1.2), st.floats(0.0, 400.0))
def test_truncated_ppf_monotone_nonnegative(mu, sigma, e):
    rem = D.Dist.of(D.from_lognormal(mu, sigma, PROV)).truncate_below(e)
    x = rem.ppf(U)
    assert np.all(np.diff(x) >= -1e-6) and np.all(x >= 0)


def test_schema_rejects_bad_quantiles():
    with pytest.raises(ValueError):
        DurationDistribution(family="point", params={"value": 1}, quantiles={"p50": 1}, mean=1, std=0,
                             provenance=PROV)
    q = {k: 1.0 for k in QUANTILE_KEYS} | {"p90": 0.5}
    with pytest.raises(ValueError):
        DurationDistribution(family="quantile_table", quantiles=q, mean=1, std=0, provenance=PROV)
    with pytest.raises(ValueError):
        D.from_lognormal(1.0, 0.2, provenance=[])
