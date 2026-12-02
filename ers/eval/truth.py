"""The true future of a held-out world, with or without actions (E3, E5).

Rebuilds the realised schedule from `_truth/`: every item's true remaining stage durations from `as_of`, the
realised activity durations, and the open package delivered by the awarded bid's true durations. Actions use
their TRUE outcomes (expedite success and days saved, real air-freight days, the alternative source's real
durations) through the same effect code as the planner (`planner.effects.apply_actions` with success forced to
the truth), so the planner is scored on reality, never on its own model.

Realized cost = delay_cost_per_day × days late + action spend + temporary-power rental.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from ers.common import dist as CD
from ers.common import provenance as prov
from ers.common.dates import to_offset
from ers.common.io import read_json
from ers.eval.common import Truth, truth
from ers.schema import Action, Activity, Item, ItemBelief, Project, StageBelief, StageRecord
from ers.schema.core import Stage
from ers.specialists.planner.effects import apply_actions
from ers.specialists.simulator.engine import forward
from ers.specialists.simulator.graph import build_graph, item_node_id

DUR = ("SUBMITTAL_PREP", "SUBMITTAL_REVIEW", "FABRICATION", "FAT", "SHIPPING")


_TP = prov.input_ref("truth", note="eval only")


def _point(v: float):
    return CD.point(max(0.0, float(v)), [_TP])


@dataclass
class Outcome:
    energization: date
    days_late: int
    delay_cost: float
    spend: float
    rental: float
    actions: list[str] = field(default_factory=list)

    @property
    def total(self) -> float:
        return self.delay_cost + self.spend + self.rental

    def to_dict(self) -> dict:
        return {"energization": self.energization.isoformat(), "days_late": self.days_late,
                "delay_cost": self.delay_cost, "spend": self.spend, "rental": self.rental, "total": self.total,
                "actions": self.actions}


class TrueWorld:
    def __init__(self, w: Path, award_bid: str | None = None):
        self.w = Path(w)
        self.t: Truth = truth(self.w)
        self.project = Project.model_validate(read_json(self.w / "project.json"))
        self.items = [Item.model_validate(i) for i in read_json(self.w / "items.json")]
        self.activities = [Activity.model_validate(a) for a in read_json(self.w / "activities.json")]
        self.catalog = {a["action_id"]: Action.model_validate(a) for a in read_json(self.w / "catalog" / "actions.json")}
        bids = read_json(self.w / "catalog" / "bids.json")
        self.package = bids
        self.award_bid = award_bid or self.t.energization.get("baseline_award_bid")
        self.as_of = self.project.as_of

    # ---------------------------------------------------------------- truth chains
    def true_chain(self, item_id: str) -> tuple[list[StageRecord], dict[str, float], float | None]:
        """(completed stage records, remaining durations by stage from as_of, start offset or None)."""
        ti = self.t.items[item_id]
        as_of = self.as_of
        if not ti["awarded"]:
            bt = self.t.catalog["bids"][self.award_bid]
            start = to_offset(date.fromisoformat(self.package["award_date"]), as_of)
            return [], {s: float(bt["durations"][s]) for s in DUR}, max(start, 0.0)
        actual = {s: date.fromisoformat(d) for s, d in ti["actual"].items()}
        order = date.fromisoformat(ti["order_date"])
        done: list[StageRecord] = []
        remaining: dict[str, float] = {}
        prev = order
        start_off = None
        for s in DUR:
            fin = actual[s]
            if fin <= as_of:
                done.append(StageRecord(stage=Stage(s), status="COMPLETE", actual_start=min(prev, fin),
                                        actual_finish=fin))
            elif prev <= as_of:
                remaining[s] = float((fin - as_of).days)              # in progress: what is left
            else:
                if not remaining:
                    start_off = float((prev - as_of).days)            # chain starts in the future
                remaining[s] = float(ti["durations"][s])
            prev = fin
        if actual["ON_SITE"] <= as_of:
            done.append(StageRecord(stage=Stage.ON_SITE, status="COMPLETE", actual_start=actual["ON_SITE"],
                                    actual_finish=actual["ON_SITE"]))
        return done, remaining, start_off

    def _beliefs(self, alt: dict[str, dict]) -> tuple[list[ItemBelief], dict[str, float], dict[str, float]]:
        beliefs, durs, start = [], {}, {}
        for it in self.items:
            if it.item_id in alt:                                     # re-sourced: new order 7 days out
                a = alt[it.item_id]
                done, rem, st = [], {s: float(a["durations"][s]) for s in DUR}, float(a.get("order_delay", 7))
            else:
                done, rem, st = self.true_chain(it.item_id)
            beliefs.append(ItemBelief(item_id=it.item_id, completed=done, provenance=[_TP],
                                      remaining=[StageBelief(stage=Stage(s), duration=_point(v), sources=["INPUT"])
                                                 for s, v in rem.items()]))
            for s, v in rem.items():
                durs[item_node_id(it.item_id, s)] = v
            if st is not None:
                start[it.item_id] = st
        return beliefs, durs, start

    def truth_actions(self, actions: list[Action]) -> tuple[list[Action], dict[str, dict]]:
        """Actions with their true outcomes; ALT_SOURCE is returned separately (it replaces the item's chain)."""
        out, alt = [], {}
        for a in actions:
            ta = self.t.catalog["actions"].get(a.action_id, {})
            e = dict(a.effect)
            if a.kind == "EXPEDITE":
                e.update(p_success=1.0 if ta.get("success", True) else 0.0,
                         days_saved=float(ta.get("days_saved", e.get("days_saved", 0.0))))
            elif a.kind == "AIR_FREIGHT":
                e["shipping_days"] = float(ta.get("shipping_days", e.get("shipping_days", 0.0)))
            elif a.kind == "ALT_SOURCE":
                alt[a.item_id] = {"durations": ta["durations"], "order_delay": e.get("order_delay_days", 7)}
                continue
            out.append(a.model_copy(update={"effect": e}))
        return out, alt

    # ---------------------------------------------------------------- outcome
    def outcome(self, action_ids: list[str] | list[Action] = ()) -> Outcome:
        acts = [a if isinstance(a, Action) else self.catalog[a] for a in action_ids]
        tacts, alt = self.truth_actions(acts)
        beliefs, durs, start = self._beliefs(alt)
        g = build_graph(beliefs, self.activities, self.as_of, item_start=start)
        D = np.zeros((1, g.n))
        for j, nd in enumerate(g.nodes):
            if nd.kind != "dur":
                continue
            if nd.activity_id is not None:
                D[0, j] = float(self.t.activities[nd.activity_id])
            else:
                D[0, j] = durs.get(nd.id, 0.0)
        ap = apply_actions(g, D, tacts, seed=0)
        F, _ = forward(ap.graph, ap.D, track=False)
        te_off = float(F[0, ap.graph.energization])
        rental = float(ap.cost_fn(F)[0]) if ap.cost_fn is not None else 0.0
        te = self.as_of + timedelta(days=int(math.ceil(te_off - 1e-9)))
        late = max(0, (te - self.project.target_energization).days)
        return Outcome(te, late, late * self.project.delay_cost_per_day, float(sum(a.cost for a in acts)), rental,
                       sorted(a.action_id for a in acts))


__all__ = ["TrueWorld", "Outcome"]
