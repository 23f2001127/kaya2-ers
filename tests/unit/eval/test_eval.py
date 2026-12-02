"""Phase 7 harness: the true-future evaluator, baseline policies and small eval pieces."""

from datetime import date

import pytest

from ers.eval.common import parse_seeds
from ers.eval.e4_shapley import counterexample
from ers.eval.policies import fill
from ers.eval.truth import TrueWorld


def test_parse_seeds():
    assert parse_seeds("10000-10003,10010") == [10000, 10001, 10002, 10003, 10010]
    assert parse_seeds([3, 1, 3]) == [1, 3]


@pytest.fixture(scope="module")
def tw(world42):
    return TrueWorld(world42)


def test_truth_reproduces_generator_energization(tw):
    o = tw.outcome([])
    assert o.energization == date.fromisoformat(tw.t.energization["actual_no_action"])
    assert o.spend == 0 and o.rental == 0
    assert o.delay_cost == o.days_late * tw.project.delay_cost_per_day


def test_failed_expedite_only_costs_money(tw):
    base = tw.outcome([])
    failed = [a for a, t in tw.t.catalog["actions"].items() if t.get("success") is False]
    if not failed:
        pytest.skip("no failed expedite in this world")
    o = tw.outcome([failed[0]])
    assert o.energization == base.energization and o.spend == tw.catalog[failed[0]].cost


def test_successful_expedite_never_delays(tw):
    base = tw.outcome([])
    for aid, t in tw.t.catalog["actions"].items():
        if t.get("success"):
            assert tw.outcome([aid]).energization <= base.energization


def test_fill_respects_budget_and_exclusive_groups(tw):
    cat = list(tw.catalog.values())
    order = sorted({a.item_id for a in cat if a.item_id})
    chosen = fill(order, cat, 200_000)
    acts = [tw.catalog[a] for a in chosen]
    assert sum(a.cost for a in acts) <= 200_000
    groups = [a.exclusive_group for a in acts if a.exclusive_group]
    assert len(groups) == len(set(groups))


def test_criticality_is_not_cost():
    ce = counterexample(n=5000)
    assert ce["criticality"]["A"] > ce["criticality"]["B"]
    assert ce["shapley"]["B"] > ce["shapley"]["A"]
    assert abs(ce["shapley"]["A"] + ce["shapley"]["B"] - ce["expected_loss"]) < 1e-6 * ce["expected_loss"]  # plan loss is 0
