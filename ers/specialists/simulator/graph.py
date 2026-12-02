"""Project dependency graph (T3.4.1, MD §7.4).

Nodes (time = days after as_of):
  dur     finish = max(earliest, max_pred(finish_pred + lag)) + d          d ~ the node's duration Dist
  anchor  finish = max(a, max_pred(finish_pred + lag))                     a ~ the node's finish-date Dist
  fixed   finish = value                                                    (completed milestone)
  input   finish = a column supplied by the caller                          (used by Shapley / what-if)

Each item contributes its remaining stage nodes `item:<id>:<STAGE>` in chain order, ending at
`item:<id>:ON_SITE`, which install activities reference. Activities are `dur` nodes with their own
predecessors and earliest starts. The energization milestone is the node `ENERGIZATION`.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date

import numpy as np

from ers.common.dates import to_offset
from ers.common.dist import Dist
from ers.schema import Activity, ItemBelief, Stage

ENERGIZATION = "ENERGIZATION"
ENERGIZATION_ACTIVITY = "ms_energization"
DUR_ORDER = [Stage.SUBMITTAL_PREP, Stage.SUBMITTAL_REVIEW, Stage.RELEASE, Stage.FABRICATION, Stage.FAT,
             Stage.SHIPPING, Stage.ON_SITE]
# which factor types load on which stage (prefixes of correlation-factor ids)
STAGE_FACTORS: dict[str, tuple[str, ...]] = {
    "FABRICATION": ("fac:", "cmdty:"),
    "FAT": ("fac:",),
    "SHIPPING": ("log:",),
}
FAT_FACTORY_SCALE = 0.5


@dataclass
class Node:
    id: str
    kind: str                                  # dur | anchor | fixed | input
    dist: Dist | None = None
    value: float = 0.0
    preds: list[tuple[str, float]] = field(default_factory=list)   # (pred id, lag days)
    earliest: float | None = None
    factors: dict[str, float] = field(default_factory=dict)
    item_id: str | None = None
    stage: str | None = None
    activity_id: str | None = None
    confidence: float = 1.0
    meta: dict = field(default_factory=dict)   # e.g. {"absorbed": {stage: Dist}} for anchored milestones

    @property
    def uncertain(self) -> bool:
        return self.kind in ("dur", "anchor") and self.dist is not None and not (
            self.dist.family == "point" and not self.dist.is_truncated)


def item_node_id(item_id: str, stage: str | Stage) -> str:
    return f"item:{item_id}:{Stage(stage).value}"


def stage_factors(stage: str, factors: Mapping[str, float], anchored: bool = False) -> dict[str, float]:
    """Loadings of one stage node. An anchored milestone integrates the whole remaining chain: all factors."""
    if anchored:
        return dict(factors)
    out = {}
    for f, v in factors.items():
        if any(f.startswith(p) for p in STAGE_FACTORS.get(stage, ())):
            out[f] = v * (FAT_FACTORY_SCALE if stage == "FAT" else 1.0)
    return out


@dataclass
class Graph:
    nodes: list[Node]                          # topological order
    index: dict[str, int]
    pred_idx: list[np.ndarray]
    pred_lag: list[np.ndarray]
    energization: int
    item_onsite: dict[str, int]
    item_nodes: dict[str, list[int]]
    as_of: date

    @property
    def n(self) -> int:
        return len(self.nodes)

    def uncertain_idx(self) -> list[int]:
        return [j for j, nd in enumerate(self.nodes) if nd.uncertain]

    def node(self, node_id: str) -> Node:
        return self.nodes[self.index[node_id]]

    def specs(self) -> list[Node]:
        return [replace(nd, preds=list(nd.preds), factors=dict(nd.factors), meta=dict(nd.meta)) for nd in self.nodes]


def compile_graph(nodes: Iterable[Node], as_of: date, energization: str = ENERGIZATION) -> Graph:
    """Validate (unique ids, resolvable predecessors, acyclic) and order topologically (stable, Kahn)."""
    nodes = list(nodes)
    ids = [nd.id for nd in nodes]
    if len(set(ids)) != len(ids):
        dup = sorted({i for i in ids if ids.count(i) > 1})
        raise ValueError(f"duplicate node ids: {dup[:5]}")
    pos = {nid: k for k, nid in enumerate(ids)}
    for nd in nodes:
        for p, _ in nd.preds:
            if p not in pos:
                raise ValueError(f"{nd.id}: unknown predecessor {p}")
    indeg = {nd.id: len(nd.preds) for nd in nodes}
    succ: dict[str, list[str]] = {nd.id: [] for nd in nodes}
    for nd in nodes:
        for p, _ in nd.preds:
            succ[p].append(nd.id)
    import heapq
    ready = [pos[n] for n, d in indeg.items() if d == 0]
    heapq.heapify(ready)
    order: list[int] = []
    while ready:
        k = heapq.heappop(ready)
        order.append(k)
        for s in succ[ids[k]]:
            indeg[s] -= 1
            if indeg[s] == 0:
                heapq.heappush(ready, pos[s])
    if len(order) != len(nodes):
        cyc = sorted(n for n, d in indeg.items() if d > 0)
        raise ValueError(f"schedule graph has a cycle through: {cyc[:6]}")
    ordered = [nodes[k] for k in order]
    index = {nd.id: j for j, nd in enumerate(ordered)}
    if energization not in index:
        raise ValueError(f"no {energization} node")
    pred_idx = [np.array([index[p] for p, _ in nd.preds], dtype=np.int64) for nd in ordered]
    pred_lag = [np.array([lag for _, lag in nd.preds], dtype=np.float32) for nd in ordered]
    item_onsite, item_nodes = {}, {}
    for j, nd in enumerate(ordered):
        if nd.item_id is not None and nd.stage is not None:
            item_nodes.setdefault(nd.item_id, []).append(j)
            if nd.stage == Stage.ON_SITE.value:
                item_onsite[nd.item_id] = j
    return Graph(ordered, index, pred_idx, pred_lag, index[energization], item_onsite, item_nodes, as_of)


def item_nodes_from_belief(b: ItemBelief, as_of: date, start: float | None = None,
                           loading_scale: float = 1.0) -> list[Node]:
    """Remaining-stage chain of one item. Completed ON_SITE → a fixed node at its actual offset."""
    facs = {f: v * loading_scale for f, v in b.correlation_factors.items()}
    onsite_done = next((r for r in b.completed if r.stage == Stage.ON_SITE and r.actual_finish), None)
    if onsite_done is not None:
        return [Node(item_node_id(b.item_id, Stage.ON_SITE), "fixed", value=to_offset(onsite_done.actual_finish, as_of),
                     item_id=b.item_id, stage=Stage.ON_SITE.value)]
    out: list[Node] = []
    prev: str | None = None
    ordered = sorted(b.remaining, key=lambda s: DUR_ORDER.index(Stage(s.stage)))
    # stages before an anchored milestone are absorbed into it (kept as metadata for action effects)
    last_anchor = max((k for k, sb in enumerate(ordered) if sb.finish_date is not None), default=-1)
    absorbed = {sb.stage.value: Dist.of(sb.duration) for sb in ordered[:last_anchor]
                if sb.duration is not None and sb.finish_date is None}
    for k, sb in enumerate(ordered):
        if k < last_anchor and sb.finish_date is None:
            continue
        nid = item_node_id(b.item_id, sb.stage)
        preds = [(prev, 0.0)] if prev else []
        earliest = None if prev else (start if start is not None else 0.0)
        if sb.finish_date is not None:
            off = Dist.of(sb.finish_date.offset)
            shift = to_offset(sb.finish_date.anchor, as_of)
            if shift:
                off = Dist("quantile_table", quantiles={q: v + shift for q, v in off.quantiles().items()},
                           lower_bound=off.lower_bound + shift)
            nd = Node(nid, "anchor", dist=off, preds=preds, earliest=earliest,
                      factors=stage_factors(sb.stage, facs, anchored=True), item_id=b.item_id, stage=sb.stage.value,
                      confidence=b.confidence, meta={"absorbed": absorbed} if k == last_anchor else {})
        elif sb.duration is not None:
            nd = Node(nid, "dur", dist=Dist.of(sb.duration), preds=preds, earliest=earliest,
                      factors=stage_factors(sb.stage.value, facs), item_id=b.item_id, stage=sb.stage.value,
                      confidence=b.confidence)
        else:
            nd = Node(nid, "dur", dist=Dist("point", {"value": 0.0}), preds=preds, earliest=earliest,
                      item_id=b.item_id, stage=sb.stage.value)
        out.append(nd)
        prev = nid
    onsite = item_node_id(b.item_id, Stage.ON_SITE)
    if not out or out[-1].id != onsite:
        out.append(Node(onsite, "dur", dist=Dist("point", {"value": 0.0}),
                        preds=[(prev, 0.0)] if prev else [], earliest=None if prev else (start or 0.0),
                        item_id=b.item_id, stage=Stage.ON_SITE.value, confidence=b.confidence))
    return out


def activity_node(a: Activity, as_of: date) -> Node:
    preds = [(p, 0.0) for p in a.predecessors]
    nid = ENERGIZATION if a.activity_id == ENERGIZATION_ACTIVITY else a.activity_id
    earliest = to_offset(a.earliest_start, as_of) if a.earliest_start else None
    return Node(nid, "dur", dist=Dist.of(a.duration), preds=preds, earliest=earliest, activity_id=a.activity_id)


def build_graph(beliefs: Sequence[ItemBelief], activities: Sequence[Activity], as_of: date, *,
                item_start: Mapping[str, float] | None = None, loading_scale: float = 1.0) -> Graph:
    nodes: list[Node] = []
    for b in beliefs:
        nodes += item_nodes_from_belief(b, as_of, (item_start or {}).get(b.item_id), loading_scale)
    have = {nd.id for nd in nodes}
    rename = {ENERGIZATION_ACTIVITY: ENERGIZATION}
    for a in activities:
        nd = activity_node(a, as_of)
        nd.preds = [(rename.get(p, p), lag) for p, lag in nd.preds]
        missing = [p for p, _ in nd.preds if p.startswith("item:") and p not in have]
        if missing:
            raise ValueError(f"{a.activity_id}: no belief for {missing[:3]}")
        nodes.append(nd)
    return compile_graph(nodes, as_of)


def with_edge_changes(g: Graph, changes: Sequence[Mapping]) -> Graph:
    """RESEQUENCE / TEMP_POWER edits: [{"activity": id, "add_pred"|"remove_pred": id, "lag": float?}]."""
    specs = g.specs()
    by_id = {nd.id: nd for nd in specs}
    for ch in changes:
        aid = ch["activity"]
        aid = ENERGIZATION if aid == ENERGIZATION_ACTIVITY else aid
        nd = by_id[aid]
        if "remove_pred" in ch:
            nd.preds = [(p, lag) for p, lag in nd.preds if p != ch["remove_pred"]]
        if "add_pred" in ch:
            nd.preds.append((ch["add_pred"], float(ch.get("lag", 0.0))))
    return compile_graph(specs, g.as_of)


def as_inputs(g: Graph, node_ids: Iterable[str]) -> Graph:
    """Turn the given nodes into `input` nodes (their finish is supplied per scenario) and drop their ancestors
    that nothing else needs. Used by Shapley: item ON_SITE finishes become inputs to the activity network."""
    keep_inputs = set(node_ids)
    specs = g.specs()
    for nd in specs:
        if nd.id in keep_inputs:
            nd.kind, nd.preds, nd.dist, nd.factors = "input", [], None, {}
    # drop nodes not reachable backwards from ENERGIZATION
    by_id = {nd.id: nd for nd in specs}
    need, stack = set(), [ENERGIZATION]
    while stack:
        x = stack.pop()
        if x in need:
            continue
        need.add(x)
        stack.extend(p for p, _ in by_id[x].preds)
    return compile_graph([nd for nd in specs if nd.id in need], g.as_of)
