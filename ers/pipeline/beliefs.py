"""Build `ItemBelief`s from S2 (outside view) and S3 (inside view) for the simulator (MD §5.3 steps 3–4).

Per item:
  * completed stages are fixed (ACTUAL);
  * remaining stages get S2's calibrated durations (in-progress ones truncated);
  * if a live, non-retracted promise exists for ON_SITE (or FAT), S3 adjusts it for the vendor's track record and
    fuses it with S2's sum of the remaining stages up to that milestone → one anchored StageBelief (FUSED);
  * correlation factors: the item's factory, its commodity and its logistics lane (engine default loadings).
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from ers.common import provenance as prov
from ers.common.config import get_settings
from ers.common.dist import from_samples
from ers.schema import EquipmentCategory as Cat
from ers.schema import Item, ItemBelief, PromiseEvent, Stage, StageBelief
from ers.specialists.forecaster import service as S2
from ers.specialists.forecaster.fit import ForecasterModel
from ers.specialists.forecaster.orderby import chain_samples
from ers.specialists.reliability import service as S3
from ers.specialists.reliability.model import ReliabilityModel

# commodity exposure by category (engine-side domain mapping; the factor names are model choices)
COMMODITY = {
    Cat.POWER_TRANSFORMER: "GOES", Cat.UNIT_SUB_TRANSFORMER: "GOES", Cat.MV_SWITCHGEAR: "COPPER",
    Cat.LV_SWITCHBOARD: "COPPER", Cat.BUSWAY: "COPPER", Cat.PDU: "COPPER", Cat.GENERATOR: "ENGINES",
    Cat.UPS: "ELECTRONICS", Cat.CHILLER: "HVAC",
}
ANCHOR_STAGES = (Stage.ON_SITE, Stage.FAT)
STAGE_CHAIN = [Stage.SUBMITTAL_PREP, Stage.SUBMITTAL_REVIEW, Stage.FABRICATION, Stage.FAT, Stage.SHIPPING]


def correlation_factors(item: Item) -> dict[str, float]:
    lam = get_settings().copula.loadings
    out = {}
    fac = item.attributes.get("factory_id")
    if fac:
        out[f"fac:{fac}"] = lam.get("factory", 0.0)
    out[f"cmdty:{COMMODITY.get(item.category, 'OTHER')}"] = lam.get("commodity", 0.0)
    reg = item.attributes.get("ship_region")
    if reg:
        out[f"log:{reg}"] = lam.get("logistics", 0.0)
    return out


def latest_promises(events: Sequence[PromiseEvent], as_of: date) -> dict[tuple[str, Stage], PromiseEvent]:
    """Most recent usable promise per (item, milestone) stated on or before as_of. A retraction voids earlier ones."""
    best: dict[tuple[str, Stage], PromiseEvent] = {}
    for ev in sorted(events, key=lambda e: (e.stated_at, e.event_id)):
        if ev.item_id is None or ev.stated_at > as_of or ev.event_type != "PROMISE":
            continue
        key = (ev.item_id, Stage(ev.stage))
        if "RETRACTION" in ev.flags:
            best.pop(key, None)
            continue
        if ev.promised_date is None or "AMBIGUOUS_LINK" in ev.flags:
            continue
        best[key] = ev
    return best


def build_beliefs(items: Sequence[Item], as_of: date, forecaster: ForecasterModel, reliability: ReliabilityModel,
                  events: Sequence[PromiseEvent] = (), *, seed: int = 0, repo=None,
                  project_id: str | None = None) -> tuple[list[ItemBelief], list[str]]:
    promises = latest_promises(events, as_of)
    beliefs, notes = [], []
    for it in items:
        completed = [r for r in it.stages if r.status == "COMPLETE"]
        if any(r.stage == Stage.ON_SITE for r in completed):
            beliefs.append(ItemBelief(item_id=it.item_id, completed=completed, remaining=[],
                                      correlation_factors={}, confidence=1.0,
                                      provenance=[prov.input_ref(f"items.json:{it.item_id}", note="on site")]))
            continue
        fenv = S2.forecast_lead_time(it, as_of, forecaster)
        stages = fenv.result.stages
        conf = fenv.confidence.score
        provs = list(fenv.provenance[:6])
        remaining: list[StageBelief] = []
        anchor = next(((s, promises[(it.item_id, s)]) for s in ANCHOR_STAGES if (it.item_id, s) in promises), None)
        if anchor is not None and it.vendor_id is not None:
            stage, ev = anchor
            upto = [s for s in STAGE_CHAIN if s in stages and STAGE_CHAIN.index(s) <= STAGE_CHAIN.index(
                Stage.SHIPPING if stage == Stage.ON_SITE else Stage.FAT)]
            outside = from_samples(chain_samples([stages[s] for s in upto], 8000, seed),
                                   [p for s in upto for p in stages[s].provenance][:6])
            inside = S3.adjust_promise(ev, reliability, as_of=as_of, repo=repo, project_id=project_id)
            fused = S3.fuse_belief(inside.result, outside, stage=stage, vendor_confidence=inside.confidence.score)
            # the stages up to the milestone stay listed: the simulator absorbs them into the anchor and uses
            # them only to model actions (expedite, air freight) on an anchored item
            remaining += [StageBelief(stage=s, duration=stages[s], sources=["FORECASTER"]) for s in upto]
            remaining.append(fused.result)
            remaining += [StageBelief(stage=s, duration=stages[s], sources=["FORECASTER"]) for s in STAGE_CHAIN
                          if s in stages and s not in upto]
            conf *= fused.confidence.score
            provs = list(fused.provenance[:8]) + provs[:2]
            if fused.needs_human:
                notes.append(f"{it.item_id}: {fused.human_reason}")
        else:
            remaining = [StageBelief(stage=s, duration=dd, sources=["FORECASTER"]) for s, dd in stages.items()]
        if fenv.needs_human:
            notes.append(f"{it.item_id}: {fenv.human_reason}")
        beliefs.append(ItemBelief(item_id=it.item_id, completed=completed, remaining=remaining,
                                  correlation_factors=correlation_factors(it), confidence=float(conf),
                                  provenance=provs or [prov.input_ref(f"items.json:{it.item_id}")]))
    return beliefs, notes


def quote_belief(item: Item, vendor_id: str, as_of: date, forecaster: ForecasterModel, reliability: ReliabilityModel,
                 *, source, quoted_lead_time_days: float | None = None, quoted_date: date | None = None,
                 quoted_at: date | None = None, order_date: date | None = None, region: str | None = None,
                 factory_id: str | None = None, seed: int = 0):
    """Belief about when `item` would arrive if ordered from `vendor_id` on `order_date` under its quote.

    inside  = S3.adjust_promise(quote, vendor)   outside = S2 chain for this vendor (all stages ahead)
    → S3.fuse_belief → (StageBelief ON_SITE anchored at as_of, vendor confidence, disagreement z).
    Used for ALT_SOURCE offers (S5) and bids (S6).
    """
    from datetime import timedelta

    from ers.schema import Confidence, LinkResult, StageRecord

    order_date = order_date or as_of
    quoted_at = quoted_at or as_of
    attrs = dict(item.attributes)
    attrs.pop("factory_id", None)
    attrs.pop("ship_region", None)
    if region:
        attrs["ship_region"] = region
    if factory_id:
        attrs["factory_id"] = factory_id
    fresh = item.model_copy(update={
        "vendor_id": vendor_id, "attributes": attrs,
        "stages": [StageRecord(stage=r.stage, status="NOT_STARTED", planned_finish=r.planned_finish)
                   for r in item.stages]})
    f = S2.forecast_lead_time(fresh, order_date, forecaster, vendor_id=vendor_id)
    st = f.result.stages
    lead = (order_date - as_of).days
    outside = from_samples(chain_samples([st[s] for s in STAGE_CHAIN if s in st], 8000, seed) + lead,
                           [p for s in STAGE_CHAIN if s in st for p in st[s].provenance][:6])
    promised = quoted_date or (order_date + timedelta(days=round(float(quoted_lead_time_days or 0))))
    q = source.quote or f"quote from {vendor_id}"
    ev = PromiseEvent(event_id=f"quote_{vendor_id}_{item.item_id}", doc_id=source.ref, item_id=item.item_id,
                      vendor_id=vendor_id, stage=Stage.ON_SITE, promised_date=promised, stated_at=quoted_at,
                      horizon_days=float((promised - quoted_at).days), date_resolution="EXPLICIT", raw_quote=q,
                      quote_span=(0, len(q)), link=LinkResult(link_confidence=1.0),
                      confidence=Confidence(score=1.0, basis="catalog/bid input"), provenance=[source])
    inside = S3.adjust_promise(ev, reliability, as_of=as_of)
    fused = S3.fuse_belief(inside.result, outside, stage=Stage.ON_SITE, vendor_confidence=inside.confidence.score)
    conf = f.confidence.score * fused.confidence.score
    return fused.result, float(conf), float(fused.result.disagreement_z or 0.0), inside
