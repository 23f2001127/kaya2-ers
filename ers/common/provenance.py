"""Provenance constructors (T1.6). Every number the suite outputs carries one of these."""

from __future__ import annotations

from collections.abc import Iterable

from ers.schema.envelope import Provenance


def doc(doc_id: str, span: tuple[int, int] | None = None, line: int | None = None, quote: str | None = None,
        timestamp: str | None = None, note: str | None = None) -> Provenance:
    parts = []
    if span is not None:
        parts.append(f"chars {span[0]}-{span[1]}")
    if line is not None:
        parts.append(f"line {line}")
    if timestamp:
        parts.append(timestamp)
    return Provenance(source_type="DOCUMENT", ref=doc_id, locator="; ".join(parts) or None, quote=quote, note=note)


def row(path: str, ids: Iterable[str | int] | None = None, note: str | None = None, max_ids: int = 12) -> Provenance:
    ids = [str(i) for i in (ids or [])]
    locator = None
    if ids:
        shown = ", ".join(ids[:max_ids])
        locator = f"rows {shown}" + (f" (+{len(ids) - max_ids} more)" if len(ids) > max_ids else "")
    return Provenance(source_type="DATASET_ROW", ref=path, locator=locator,
                      note=note or (f"{len(ids)} rows" if ids else None))


def bench(url: str, quote: str | None, note: str | None = None) -> Provenance:
    return Provenance(source_type="BENCHMARK", ref=url, quote=quote, note=note)


def model(name: str, version: str, seed: int | None = None, note: str | None = None) -> Provenance:
    loc = f"seed {seed}" if seed is not None else None
    return Provenance(source_type="MODEL", ref=f"{name}@{version}", locator=loc, note=note)


def input_ref(ref: str, note: str | None = None) -> Provenance:
    return Provenance(source_type="INPUT", ref=ref, note=note)


def human(approval_id: str, note: str | None = None) -> Provenance:
    return Provenance(source_type="HUMAN", ref=approval_id, note=note)


def dedupe(provs: Iterable[Provenance], limit: int | None = None) -> list[Provenance]:
    seen, out = set(), []
    for p in provs:
        key = (p.source_type, p.ref, p.locator)
        if key not in seen:
            seen.add(key)
            out.append(p)
    return out[:limit] if limit else out
