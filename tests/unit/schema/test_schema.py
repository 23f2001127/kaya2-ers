from datetime import date, datetime

import pytest
from pydantic import ValidationError

from ers.common import dist as D
from ers.common.confidence import make_confidence
from ers.common.envelope import make_envelope
from ers.common.provenance import doc, model
from ers.schema import (
    Bid,
    Envelope,
    EquipmentCategory,
    Item,
    LinkResult,
    PromiseEvent,
    Stage,
    StageRecord,
    Vendor,
)
from ers.schema.export import export_schemas

P = [model("t", "0")]


def test_vendor_name_must_be_synthetic():
    Vendor(vendor_id="ven_a", display_name="Vendor-A (synthetic)", categories=[EquipmentCategory.UPS],
           factories=["fac_a1"])
    with pytest.raises(ValidationError):
        Vendor(vendor_id="ven_a", display_name="Acme Power", categories=[], factories=[])


def test_item_rejects_model_numbers_and_bad_stage_order():
    base = dict(item_id="SG-B-02", category="LV_SWITCHBOARD", roj_date=date(2027, 5, 1),
                install_activity_id="act_install_SG-B-02")
    Item(description="480V 4000A switchboard", **base)
    with pytest.raises(ValidationError):
        Item(description="Switchboard model XQ-4410B", **base)
    with pytest.raises(ValidationError):
        Item(description="ok", stages=[StageRecord(stage=Stage.FAT, status="NOT_STARTED"),
                                       StageRecord(stage=Stage.FABRICATION, status="NOT_STARTED")], **base)


def test_stage_record_consistency():
    with pytest.raises(ValidationError):
        StageRecord(stage=Stage.FAT, status="COMPLETE")


def test_promise_event_requires_provenance_and_horizon():
    kw = dict(event_id="evt_1", doc_id="doc_1", item_id="SG-B-02", vendor_id="ven_a", stage=Stage.FAT,
              promised_date=date(2027, 1, 15), stated_at=date(2026, 12, 1), horizon_days=45,
              date_resolution="EXPLICIT", raw_quote="FAT on 15 January", quote_span=(10, 27),
              link=LinkResult(candidates=[("SG-B-02", 1.0)], method=["EXACT_TAG"], link_confidence=1.0),
              confidence=make_confidence({"x": 0.9}, "t"), provenance=[doc("doc_1", (10, 27))])
    PromiseEvent(**kw)
    with pytest.raises(ValidationError):
        PromiseEvent(**(kw | {"provenance": []}))
    with pytest.raises(ValidationError):
        PromiseEvent(**(kw | {"horizon_days": None}))


def test_bid_needs_exactly_one_quote():
    src = doc("doc_bid_1")
    Bid(bid_id="b1", vendor_id="v", price=1e5, quoted_lead_time_days=300, source=src)
    with pytest.raises(ValidationError):
        Bid(bid_id="b1", vendor_id="v", price=1e5, source=src)


def test_envelope_round_trip_and_human_reason():
    dd = D.from_lognormal(5.0, 0.3, P)
    env = make_envelope("forecaster", "t", date(2026, 11, 30), dd, make_confidence({"c": 0.3}, "low"), P, 0.5)
    assert env.needs_human and "below threshold" in env.human_reason
    back = Envelope[type(dd)].model_validate_json(env.model_dump_json())
    assert back.result.quantiles == dd.quantiles
    with pytest.raises(ValidationError):
        Envelope[dict](specialist="suite", tool="t", version="v", request_id="r", as_of=date(2026, 1, 1),
                       result={}, confidence=make_confidence({}, "x"), provenance=P, needs_human=True)


def test_export_schemas(tmp_path):
    paths = export_schemas(tmp_path)
    names = {p.stem for p in paths}
    assert {"DurationDistribution", "PromiseEvent", "EnergizationRisk", "Envelope", "RecoveryPlan"} <= names


def test_datetime_document():
    from ers.schema import Document
    Document(doc_id="d", kind="EMAIL", received_at=datetime(2026, 12, 1, 9), text="hi", source_path="x")
