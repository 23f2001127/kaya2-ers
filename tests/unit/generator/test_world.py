import hashlib
import json
from collections import Counter
from pathlib import Path

import pytest

from ers.common.io import read_csv, read_json, read_jsonl
from ers.generator.world import generate_world
from ers.schema import MODEL_NUMBER_RE, Activity, Item, Project, Vendor


def _tree_hash(root: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        if p.is_file():
            h.update(p.relative_to(root).as_posix().encode())
            h.update(p.read_bytes())
    return h.hexdigest()


@pytest.fixture(scope="module")
def world(world7) -> Path:
    return world7


def test_same_seed_is_byte_identical(tmp_path, world):
    again = generate_world(7, tmp_path)
    assert _tree_hash(again) == _tree_hash(world)


def test_different_seed_differs(tmp_path, world):
    other = generate_world(8, tmp_path)
    assert _tree_hash(other) != _tree_hash(world)


def test_visible_files_validate_against_schema(world):
    Project.model_validate(read_json(world / "project.json"))
    vendors = [Vendor.model_validate(v) for v in read_json(world / "vendors.json")]
    items = [Item.model_validate(i) for i in read_json(world / "items.json")]
    acts = [Activity.model_validate(a) for a in read_json(world / "activities.json")]
    assert 30 <= len(items) <= 60
    assert all(v.display_name.endswith("(synthetic)") for v in vendors)
    assert not any(MODEL_NUMBER_RE.search(i.description) for i in items)
    ids = {a.activity_id for a in acts}
    assert "ms_energization" in ids
    for a in acts:  # every predecessor resolves
        for p in a.predecessors:
            assert p in ids or (p.startswith("item:") and p.split(":")[1] in {i.item_id for i in items})


def test_label_quotes_are_substrings(world):
    docs = {d["doc_id"]: d["text"] for d in read_jsonl(world / "documents" / "documents.jsonl")}
    docs |= {d["doc_id"]: d["text"] for d in read_jsonl(world / "events" / "documents.jsonl")}
    labels = read_jsonl(world / "_truth" / "doc_labels.jsonl", allow_truth=True)
    n = 0
    for row in labels:
        for lab in row["labels"]:
            assert lab["quote"] in docs[row["doc_id"]]
            n += 1
    assert n > 50
    for text in docs.values():
        assert "SYNTHETIC DOCUMENT FOR HACKATHON DEMO" in text


def test_history_depth(world):
    orders = read_csv(world / "history" / "orders.csv")
    counts = Counter(r["category"] for r in orders)
    for cat in ("MV_SWITCHGEAR", "LV_SWITCHBOARD", "POWER_TRANSFORMER", "GENERATOR", "UPS", "CHILLER"):
        assert counts[cat] >= 300, (cat, counts[cat])
    promises = read_csv(world / "history" / "promises.csv")
    assert len({r["vendor_id"] for r in promises}) >= 6


def test_truth_is_hidden_and_complete(world):
    from ers.common.errors import TruthAccessError
    t = world / "_truth"
    for f in ("vendors.json", "items.json", "energization.json", "doc_labels.jsonl", "catalog.json"):
        assert (t / f).exists()
    vt = json.loads((t / "vendors.json").read_text())
    arch = {v["archetype"] for v in vt}
    assert {"honest", "strong_optimist", "padder"} <= arch
    assert any(v["late_revealing"] for v in vt)
    import ers.specialists.reliability as rel_pkg  # any non-eval module
    ns = {"__name__": rel_pkg.__name__, "read_json": read_json, "p": t / "vendors.json"}
    with pytest.raises(TruthAccessError):
        exec("read_json(p, allow_truth=True)", ns)


def test_events_and_catalog(world):
    ev = read_jsonl(world / "events" / "stream.jsonl")
    kinds = Counter(e["kind"] for e in ev)
    assert kinds["TOOL_FAILURE"] == 1 and kinds["DOC_MISSING"] == 1 and kinds["DOC_ARRIVED"] > 0
    assert [e["ts"] for e in ev] == sorted(e["ts"] for e in ev)
    acts = read_json(world / "catalog" / "actions.json")
    assert {a["kind"] for a in acts} >= {"EXPEDITE", "TEMP_POWER"}
    assert all(a["source"]["quote"] for a in acts)
    bids = read_json(world / "catalog" / "bids.json")
    assert len(bids["bids"]) >= 2
