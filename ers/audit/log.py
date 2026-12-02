"""Audit log (T1.9, MD §8.6). Every tool call appends one row; secrets are never logged."""

from __future__ import annotations

import contextlib
import functools
import os
import time
import traceback
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from ers.common.io import sha256_of

_SINKS: list[Callable[[dict], None]] = []
_CALLER = {"name": os.environ.get("ERS_CALLER", "local")}


def add_sink(sink: Callable[[dict], None]) -> None:
    """Register a sink (e.g. `Repo.audit`). With no sink, rows go nowhere (pure library use)."""
    if sink not in _SINKS:
        _SINKS.append(sink)


def clear_sinks() -> None:
    _SINKS.clear()


def set_caller(name: str) -> None:
    _CALLER["name"] = name


def _summary(out: Any) -> dict:
    row: dict[str, Any] = {}
    if out is None:
        return row
    row["needs_human"] = int(bool(getattr(out, "needs_human", False)))
    conf = getattr(out, "confidence", None)
    row["confidence"] = getattr(conf, "score", None)
    row["provenance_count"] = len(getattr(out, "provenance", []) or [])
    row["request_id"] = getattr(out, "request_id", None)
    usage = getattr(out, "llm_usage", None)
    if usage is not None:
        row.update(llm_model=usage.model, tokens_in=usage.input_tokens, tokens_out=usage.output_tokens,
                   est_cost_usd=usage.est_cost_usd)
    result = getattr(out, "result", None)
    row["output_summary"] = type(result).__name__ if result is not None else type(out).__name__
    return row


def _input_hash(args: tuple, kwargs: dict) -> str | None:
    try:
        payload = {"args": [a.model_dump(mode="json") if hasattr(a, "model_dump") else a for a in args],
                   "kwargs": {k: v.model_dump(mode="json") if hasattr(v, "model_dump") else v
                              for k, v in kwargs.items()}}
        return sha256_of(payload)
    except Exception:
        return None


def write_row(row: dict) -> None:
    for sink in list(_SINKS):
        # an audit sink failure must never break a tool call
        with contextlib.suppress(Exception):
            sink(row)


def audited(specialist: str, tool: str) -> Callable:
    """Wrap a service function: time it, hash its input, and write an audit row. Errors are logged and re-raised."""

    def deco(fn: Callable) -> Callable:
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            t0 = time.perf_counter()
            base = {"ts": datetime.now(UTC).isoformat(timespec="milliseconds"), "caller": _CALLER["name"],
                    "specialist": specialist, "tool": tool, "input_sha256": _input_hash(args, kwargs)}
            try:
                out = fn(*args, **kwargs)
            except Exception as exc:
                base.update(timing_ms=int((time.perf_counter() - t0) * 1000),
                            error=f"{type(exc).__name__}: {exc}"[:2000],
                            output_summary=traceback.format_exc(limit=2)[-500:])
                write_row(base)
                raise
            ms = int((time.perf_counter() - t0) * 1000)
            if hasattr(out, "timing_ms") and getattr(out, "timing_ms", 0) == 0:
                with contextlib.suppress(Exception):
                    out.timing_ms = ms
            base.update(_summary(out), timing_ms=ms)
            write_row(base)
            return out

        return wrapper

    return deco
