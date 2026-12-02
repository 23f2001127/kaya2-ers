"""`ers lint-data`: the "never make things up" data rules, checked mechanically (MD §8.3, plan §13).

Per generated world (visible files only; `_truth/` is never read here):
* every vendor and the project are labelled `(synthetic)`;
* every document ends with the synthetic footer;
* e-mail addresses use the reserved `.example` domain;
* no real equipment manufacturer's name appears anywhere (so no real products or model numbers can be implied).

Benchmarks: every category has a source URL and an exact quote, or is marked `assumption: true`. A missing
`verified_by` (a person still has to open the URL) is a warning, an error with `strict=True`.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

FOOTER = "-- SYNTHETIC DOCUMENT FOR HACKATHON DEMO --"
# Manufacturers of the equipment categories in the suite. Matched as whole words; the short ones case-sensitively.
BRANDS = ["Siemens", "Schneider Electric", "Square D", "Eaton", "Caterpillar", "Cummins", "Vertiv", "Trane",
          "Carrier", "Hitachi Energy", "Mitsubishi Electric", "Kohler", "Rolls-Royce", "Daikin", "Johnson Controls",
          "Legrand", "Hyundai Electric", "Toshiba", "Prolec", "WEG", "SPX", "Generac", "Piller", "Hitec", "Socomec",
          "Delta Electronics", "Starline", "Powell Industries", "Virginia Transformer", "Howard Industries",
          "ERMCO", "JST Power", "Riello", "Stulz", "Munters", "Nortek", "York", "Smardt", "Climaveneta", "ABB",
          "MTU", "GE Vernova"]
_BRAND_RE = re.compile(r"\b(" + "|".join(re.escape(b) for b in BRANDS) + r")\b")
_EMAIL_RE = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)")
TEXT_SUFFIXES = {".txt", ".json", ".jsonl", ".csv"}


def lint_world(world: str | Path) -> list[str]:
    w = Path(world)
    errors: list[str] = []
    for v in json.loads((w / "vendors.json").read_text(encoding="utf-8")):
        if not str(v.get("display_name", "")).endswith("(synthetic)"):
            errors.append(f"{w.name}: vendor {v.get('vendor_id')} is not labelled (synthetic)")
    project = json.loads((w / "project.json").read_text(encoding="utf-8"))
    if "(synthetic)" not in str(project.get("name", "")):
        errors.append(f"{w.name}: project name is not labelled (synthetic)")
    for f in sorted(p for p in w.rglob("*") if p.is_file() and p.suffix in TEXT_SUFFIXES and "_truth" not in p.parts):
        text = f.read_text(encoding="utf-8", errors="replace")
        rel = f.relative_to(w).as_posix()
        if f.suffix == ".txt" and not text.rstrip().endswith(FOOTER):
            errors.append(f"{w.name}/{rel}: missing the synthetic-document footer")
        for m in sorted(set(_BRAND_RE.findall(text))):
            errors.append(f"{w.name}/{rel}: real manufacturer name '{m}'")
        for dom in sorted(set(_EMAIL_RE.findall(text))):
            if not dom.lower().endswith(".example"):
                errors.append(f"{w.name}/{rel}: e-mail domain '{dom}' is not under .example")
    return errors


def lint_benchmarks(path: str | Path, strict: bool = False) -> tuple[list[str], list[str]]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    errors, warnings = [], []
    for cat, b in (data.get("categories") or {}).items():
        if b.get("assumption") is True:
            continue
        if not (b.get("source_url") and b.get("source_quote")):
            errors.append(f"benchmark {cat}: needs source_url + source_quote, or assumption: true")
        elif not b.get("verified_by"):
            (errors if strict else warnings).append(f"benchmark {cat}: source not yet checked by a person "
                                                    f"(verified_by is empty)")
    return errors, warnings
