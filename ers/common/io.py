"""Guarded file IO (T1.7). Hidden truth under `_truth/` is readable only by the eval harness."""

from __future__ import annotations

import csv
import hashlib
import inspect
import json
from pathlib import Path
from typing import Any

import orjson

from ers.common.errors import TruthAccessError

TRUTH_DIR = "_truth"
_TRUTH_ALLOWED_PREFIXES = ("ers.eval", "tests.", "test_")


def _caller_module() -> str:
    """Name of the first module on the stack outside this file."""
    frame = inspect.currentframe()
    while frame is not None:
        name = frame.f_globals.get("__name__", "")
        if name != __name__:
            return name
        frame = frame.f_back
    return ""


def guard_path(p: str | Path, allow_truth: bool = False) -> Path:
    path = Path(p)
    if TRUTH_DIR in path.parts:
        caller = _caller_module()
        if not allow_truth or not caller.startswith(_TRUTH_ALLOWED_PREFIXES):
            raise TruthAccessError(f"{caller} may not read hidden truth: {path}")
    return path


def read_json(p: str | Path, allow_truth: bool = False) -> Any:
    path = guard_path(p, allow_truth)
    return orjson.loads(path.read_bytes())


def read_jsonl(p: str | Path, allow_truth: bool = False) -> list[Any]:
    path = guard_path(p, allow_truth)
    return [orjson.loads(line) for line in path.read_bytes().splitlines() if line.strip()]


def read_csv(p: str | Path, allow_truth: bool = False) -> list[dict[str, str]]:
    path = guard_path(p, allow_truth)
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def read_text(p: str | Path, allow_truth: bool = False) -> str:
    return guard_path(p, allow_truth).read_text(encoding="utf-8")


def _default(o: Any) -> Any:
    if hasattr(o, "model_dump"):
        return o.model_dump(mode="json")
    if isinstance(o, (set, frozenset)):
        return sorted(o)
    if hasattr(o, "isoformat"):
        return o.isoformat()
    raise TypeError(f"not JSON serializable: {type(o).__name__}")


def canonical_json(obj: Any) -> bytes:
    """Deterministic JSON bytes (sorted keys) for hashing and byte-identical outputs."""
    if hasattr(obj, "model_dump"):
        obj = obj.model_dump(mode="json")
    return orjson.dumps(obj, default=_default, option=orjson.OPT_SORT_KEYS | orjson.OPT_SERIALIZE_NUMPY)


def sha256_of(obj: Any) -> str:
    return hashlib.sha256(canonical_json(obj)).hexdigest()


def write_json(p: str | Path, obj: Any) -> Path:
    path = Path(p)
    path.parent.mkdir(parents=True, exist_ok=True)
    if hasattr(obj, "model_dump"):
        obj = obj.model_dump(mode="json")
    path.write_bytes(orjson.dumps(obj, default=_default, option=orjson.OPT_INDENT_2 | orjson.OPT_SORT_KEYS
                                  | orjson.OPT_SERIALIZE_NUMPY) + b"\n")
    return path


def write_jsonl(p: str | Path, rows: list[Any]) -> Path:
    path = Path(p)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as fh:
        for r in rows:
            if hasattr(r, "model_dump"):
                r = r.model_dump(mode="json")
            fh.write(orjson.dumps(r, default=_default, option=orjson.OPT_SORT_KEYS | orjson.OPT_SERIALIZE_NUMPY)
                     + b"\n")
    return path


def write_csv(p: str | Path, rows: list[dict[str, Any]], fieldnames: list[str] | None = None) -> Path:
    path = Path(p)
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = fieldnames or (list(rows[0].keys()) if rows else [])
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    return path


def rel_path(p: str | Path) -> str:
    """Path relative to the repository root when inside it (no machine-specific paths in provenance)."""
    from ers.common.config import ROOT
    q = Path(p).resolve()
    try:
        return q.relative_to(ROOT).as_posix()
    except ValueError:
        return q.name


def dumps(obj: Any) -> str:
    return json.dumps(obj, indent=2, default=str)
