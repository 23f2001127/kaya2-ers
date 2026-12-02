"""`ers lint-data`: the data rules catch unlabelled vendors, real brands, real e-mail domains and missing footers."""

import json

from ers.generator.lint import FOOTER, lint_benchmarks, lint_world


def _world(tmp_path, vendor="Vendor-A (synthetic)", doc=f"Hello.\n\n{FOOTER}\n"):
    w = tmp_path / "proj_1"
    (w / "documents").mkdir(parents=True)
    (w / "vendors.json").write_text(json.dumps([{"vendor_id": "ven_a", "display_name": vendor}]), encoding="utf-8")
    (w / "project.json").write_text(json.dumps({"name": "Campus (synthetic)"}), encoding="utf-8")
    (w / "documents" / "doc_0001.txt").write_text(doc, encoding="utf-8")
    return w


def test_clean_world_passes(tmp_path):
    assert lint_world(_world(tmp_path, doc=f"From rep@vendor-a.example\n{FOOTER}\n")) == []


def test_violations_are_reported(tmp_path):
    errs = lint_world(_world(tmp_path, vendor="Vendor-A", doc="Your Siemens unit ships Friday. Mail x@real-co.com"))
    text = "\n".join(errs)
    assert "not labelled (synthetic)" in text
    assert "real manufacturer name 'Siemens'" in text
    assert "real-co.com" in text
    assert "footer" in text


def test_world_truth_is_not_read(tmp_path):
    w = _world(tmp_path)
    (w / "_truth").mkdir()
    (w / "_truth" / "notes.txt").write_text("Siemens", encoding="utf-8")
    assert lint_world(w) == []


def test_benchmarks_need_source_or_assumption(tmp_path):
    p = tmp_path / "b.yaml"
    p.write_text("categories:\n  A: {assumption: true}\n  B: {source_url: u, source_quote: q}\n  C: {lead: 1}\n",
                 encoding="utf-8")
    errors, warnings = lint_benchmarks(p)
    assert errors == ["benchmark C: needs source_url + source_quote, or assumption: true"]
    assert len(warnings) == 1 and "B" in warnings[0]
    assert len(lint_benchmarks(p, strict=True)[0]) == 2
