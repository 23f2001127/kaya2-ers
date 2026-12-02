"""Action effect models on the per-scenario duration matrix (T3.5.1, MD §7.5.2).

| kind        | effect in each scenario                                                                      |
|-------------|----------------------------------------------------------------------------------------------|
| EXPEDITE    | with prob p_success (Bernoulli per scenario): d −= days_saved, floored at min_fraction·d       |
| AIR_FREIGHT | SHIPPING duration := shipping_days                                                           |
| ALT_SOURCE  | the item's ON_SITE := the alternative's arrival (its own belief, `alt_chain`); chain dropped   |
| RESEQUENCE  | predecessor arcs added/removed (graph edit)                                                  |
| TEMP_POWER  | `activity` stops waiting on `bypass_node` (at most `max_days` early); cost daily_cost × days |

On an item whose arrival is anchored by a fused promise, EXPEDITE/AIR_FREIGHT act on the anchor through the
absorbed stage forecasts. Randomness per action is drawn from (seed, action_id), so every action set sees the
same Bernoulli outcomes and samples: common random numbers across the optimizer's comparisons.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

import numpy as np

from ers.common.dist import Dist
from ers.common.rng import child_rng
from ers.schema import Action
from ers.specialists.simulator.graph import (
    ENERGIZATION,
    ENERGIZATION_ACTIVITY,
    Graph,
    compile_graph,
    item_node_id,
)

STRUCTURAL = ("RESEQUENCE", "TEMP_POWER", "ALT_SOURCE")
DURATION = ("EXPEDITE", "AIR_FREIGHT")


@dataclass
class Applied:
    graph: Graph
    D: np.ndarray
    cost_fn: Callable[[np.ndarray], np.ndarray] | None = None
    notes: list[str] = field(default_factory=list)
    touched: set[int] = field(default_factory=set)       # node indices whose durations changed


def action_uniforms(seed: int, action_id: str, n: int, k: int = 2) -> np.ndarray:
    return child_rng(seed, "action", action_id).random((k, n))


def remap(D: np.ndarray, g_old: Graph, g_new: Graph) -> np.ndarray:
    out = np.zeros((D.shape[0], g_new.n), dtype=D.dtype)
    for j, nd in enumerate(g_new.nodes):
        if nd.id in g_old.index:
            out[:, j] = D[:, g_old.index[nd.id]]
    return out


def _act_id(a: str) -> str:
    return ENERGIZATION if a == ENERGIZATION_ACTIVITY else a


def temp_targets(e: dict) -> tuple[list[str], list[str]]:
    """(bypassed activities, activities that wait for the bypassed node instead): scalar or list form."""
    acts = list(e.get("activities") or ([e["activity"]] if e.get("activity") else []))
    reat = list(e.get("reattach") or ([e["reattach_to"]] if e.get("reattach_to") else []))
    return acts, reat


def alt_dist(effect: dict) -> Dist | None:
    ch = effect.get("alt_chain")
    if ch is None:
        return None
    if isinstance(ch, Dist):
        return ch
    return Dist(ch["family"], ch.get("params"), ch.get("quantiles"), ch.get("lower_bound", 0.0))


def structural_graph(g: Graph, actions: Sequence[Action]) -> tuple[Graph, list[str]]:
    specs = g.specs()
    by_id = {nd.id: nd for nd in specs}
    notes: list[str] = []
    for a in actions:
        e = a.effect
        if a.kind == "RESEQUENCE":
            for ch in e.get("edge_changes", []):
                nd = by_id.get(_act_id(ch["activity"]))
                if nd is None:
                    notes.append(f"{a.action_id}: unknown activity {ch['activity']}")
                    continue
                if "remove_pred" in ch:
                    nd.preds = [(p, lag) for p, lag in nd.preds if p != ch["remove_pred"]]
                if "add_pred" in ch and ch["add_pred"] in by_id:
                    nd.preds.append((ch["add_pred"], float(ch.get("lag", 0.0))))
        elif a.kind == "TEMP_POWER":
            byp = e["bypass_node"]
            acts_, reat = temp_targets(e)
            if byp not in by_id or not all(_act_id(x) in by_id for x in acts_):
                notes.append(f"{a.action_id}: unknown activity or bypass node")
                continue
            for x in acts_:
                act = by_id[_act_id(x)]
                act.preds = [(p, lag) for p, lag in act.preds if p != byp]
                act.preds.append((byp, -float(e.get("max_days", 0.0))))   # temp power covers at most max_days
            for x in reat:
                if _act_id(x) in by_id:
                    by_id[_act_id(x)].preds.append((byp, 0.0))
        elif a.kind == "ALT_SOURCE":
            nid = item_node_id(a.item_id, "ON_SITE")
            nd = by_id.get(nid)
            if nd is None or nd.kind == "fixed":
                notes.append(f"{a.action_id}: {a.item_id} has no open chain to replace")
                continue
            nd.kind, nd.preds, nd.earliest, nd.meta = "anchor", [], None, {"alt_source": a.action_id}
            nd.dist = alt_dist(e)
    return compile_graph(specs, g.as_of), notes


def apply_actions(g: Graph, D: np.ndarray, actions: Sequence[Action], seed: int,
                  structural_cache: dict | None = None) -> Applied:
    actions = sorted(actions, key=lambda a: a.action_id)
    n = D.shape[0]
    notes: list[str] = []
    struct = [a for a in actions if a.kind in STRUCTURAL]
    if struct:
        key = tuple(a.action_id for a in struct)
        if structural_cache is not None and key in structural_cache:
            g2, sn = structural_cache[key]
        else:
            g2, sn = structural_graph(g, struct)
            if structural_cache is not None:
                structural_cache[key] = (g2, sn)
        notes += sn
        D2 = remap(D, g, g2)
    else:
        g2, D2 = g, D.copy()
    touched: set[int] = set()
    costs: list[Callable[[np.ndarray], np.ndarray]] = []
    for a in actions:
        e = a.effect
        if a.kind == "ALT_SOURCE":
            j = g2.index.get(item_node_id(a.item_id, "ON_SITE"))
            dist = alt_dist(e)
            if j is None or dist is None or g2.nodes[j].meta.get("alt_source") != a.action_id:
                notes.append(f"{a.action_id}: no alternative-source belief; ignored")
                continue
            D2[:, j] = dist.ppf(action_uniforms(seed, a.action_id, n)[0])
            touched.add(j)
        elif a.kind in DURATION:
            stage = "SHIPPING" if a.kind == "AIR_FREIGHT" else str(e.get("stage") or a.stage or "FABRICATION")
            j = g2.index.get(item_node_id(a.item_id, stage))
            u = action_uniforms(seed, a.action_id, n)
            if j is not None and g2.nodes[j].kind == "dur":
                d = D2[:, j]
                if a.kind == "EXPEDITE":
                    ok = u[0] < float(e.get("p_success", 1.0))
                    new = np.maximum(d - float(e["days_saved"]), float(e.get("min_fraction", 0.5)) * d)
                    D2[:, j] = np.where(ok, new, d)
                else:
                    D2[:, j] = float(e["shipping_days"])
                touched.add(j)
                continue
            # anchored item: act on the anchor through the absorbed stage forecast
            jo = g2.index.get(item_node_id(a.item_id, "ON_SITE"))
            nd = g2.nodes[jo] if jo is not None else None
            absorbed = nd.meta.get("absorbed", {}) if nd is not None and nd.kind == "anchor" else {}
            if stage not in absorbed:
                notes.append(f"{a.action_id}: {a.item_id} {stage} is not open; no effect")
                continue
            ds = absorbed[stage].ppf(u[1])
            if a.kind == "EXPEDITE":
                ok = u[0] < float(e.get("p_success", 1.0))
                save = np.minimum(float(e["days_saved"]), (1 - float(e.get("min_fraction", 0.5))) * ds)
                D2[:, jo] = D2[:, jo] - np.where(ok, save, 0.0)
            else:
                D2[:, jo] = D2[:, jo] - np.maximum(0.0, ds - float(e["shipping_days"]))
            touched.add(jo)
        elif a.kind == "TEMP_POWER":
            ja = [g2.index.get(_act_id(x)) for x in temp_targets(e)[0]]
            jb = g2.index.get(e["bypass_node"])
            if jb is None or any(j is None for j in ja):
                continue
            daily, cap = float(e.get("daily_cost", 0.0)), float(e.get("max_days", 0.0))

            def temp_cost(F, ja=ja, jb=jb, daily=daily, cap=cap, D2=D2):
                # rental runs from the first bypassed start-up until the substation is energized
                start = np.min(np.stack([F[:, j] - D2[:, j] for j in ja]), axis=0)
                return daily * np.clip(F[:, jb].astype(np.float64) - start, 0.0, cap)

            costs.append(temp_cost)
    cost_fn = None
    if costs:
        def cost_fn(F, costs=costs):
            return np.sum([c(F) for c in costs], axis=0)
    return Applied(g2, D2, cost_fn, notes, touched)
