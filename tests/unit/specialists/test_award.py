from datetime import timedelta

from ers.common import provenance as prov
from ers.schema import Bid
from ers.specialists.award import service as S6
from ers.specialists.reliability import posterior as P


def _vendors(rm):
    scored = [(v, rm.posterior(v)) for v in rm.vendors if rm.posterior(v).n_eff >= 8]
    optimist = max(scored, key=lambda x: x[1].m)[0]
    reliable = min(scored, key=lambda x: abs(x[1].m) + P.bias_sd(x[1]))[0]
    assert optimist != reliable
    return optimist, reliable


def _bids(p, optimist, reliable, quote_days):
    day = p.as_of - timedelta(days=3)
    mk = lambda vid, price: Bid(  # noqa: E731
        bid_id=f"bid_{vid}", vendor_id=vid, price=price, quoted_lead_time_days=quote_days, quoted_at=day,
        source=prov.doc(f"doc_bid_{vid}", quote=f"delivery {quote_days:.0f} days after order"))
    return [mk(optimist, 4_000_000.0), mk(reliable, 4_300_000.0)]


def test_cheap_unreliable_loses_when_delay_is_costly_and_wins_when_free(world_inputs):
    p, items, acts, beliefs, fm, rm, _ = world_inputs
    pkg_item = next(i for i in items if i.vendor_id is None)
    package = {"package_id": "PKG-TEST", "items": [pkg_item.item_id],
               "award_date": (p.as_of + timedelta(days=21)).isoformat()}
    optimist, reliable = _vendors(rm)
    quote = float((p.target_energization - p.as_of).days - 120)  # the reliable bid lands just before D
    bids = _bids(p, optimist, reliable, quote)
    costly = p.model_copy(update={"delay_cost_per_day": 400_000.0})
    env = S6.risk_adjusted_award(package, bids, costly, beliefs, acts, items=items, forecaster=fm,
                                 reliability=rm, n_scenarios=2000, seed=4)
    assert env.result.recommended_bid_id == f"bid_{reliable}", env.result.reasons
    assert any("cheaper" in r and "late" in r for r in env.result.reasons)
    assert env.provenance and all(r.trc >= r.price for r in env.result.ranking)
    free = p.model_copy(update={"delay_cost_per_day": 1.0})
    env0 = S6.risk_adjusted_award(package, bids, free, beliefs, acts, items=items, forecaster=fm,
                                  reliability=rm, n_scenarios=2000, seed=4)
    assert env0.result.recommended_bid_id == f"bid_{optimist}"
