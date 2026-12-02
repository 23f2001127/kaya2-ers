"""Export JSON Schemas for every model to schemas/<Model>.json (T1.3)."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel

import ers.schema as S

EXPORTED: list[type[BaseModel]] = [
    getattr(S, name) for name in S.__all__ if isinstance(getattr(S, name), type)
    and issubclass(getattr(S, name), BaseModel) and name not in {"ERSModel", "Envelope"}
]


def _tuple_compat(node):
    """Rewrite draft-2020 tuples (prefixItems) as draft-07 tuples (items: [...]) for older code generators."""
    if isinstance(node, dict):
        node = {k: _tuple_compat(v) for k, v in node.items()}
        if "prefixItems" in node:
            items = node.pop("prefixItems")
            node["items"] = items
            node.setdefault("minItems", len(items))
            node.setdefault("maxItems", len(items))
        return node
    if isinstance(node, list):
        return [_tuple_compat(v) for v in node]
    return node


def _defaults_required(node):
    """Output shape: a field with a default is always present in serialized JSON, so list it as required."""
    if isinstance(node, dict):
        node = {k: _defaults_required(v) for k, v in node.items()}
        props = node.get("properties")
        if isinstance(props, dict):
            node["required"] = sorted(set(node.get("required", [])) | set(props))
        return node
    if isinstance(node, list):
        return [_defaults_required(v) for v in node]
    return node


def export_schemas(out_dir: Path | str = "schemas", mode: str = "validation", ts_compat: bool = False) -> list[Path]:
    """mode="validation" (inputs; the committed schemas/) or "serialization" (what the API returns: fields with
    defaults are always present). ts_compat rewrites tuples for TypeScript generators."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    written = []
    models = [*EXPORTED, S.Envelope[dict]]
    for model in models:
        name = "Envelope" if model is models[-1] else model.__name__
        schema = model.model_json_schema(mode=mode)
        if ts_compat:
            schema = _tuple_compat(schema)
        if mode == "serialization":
            schema = _defaults_required(schema)
        path = out / f"{name}.json"
        path.write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        written.append(path)
    return written
