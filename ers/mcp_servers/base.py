"""MCP plumbing shared by every FirstPower (ERS) server (T5.1).

Uses the official MCP Python SDK (`mcp` 2.x: `MCPServer`, formerly FastMCP). Every tool:
  * takes schema-typed arguments (inline objects, so it works without our database);
  * calls the specialist's service function (no logic lives here);
  * returns the `Envelope` as JSON (`model_dump(mode="json")`);
  * never crashes the server: an exception comes back as an Envelope with `needs_human=true` and the error.
"""

from __future__ import annotations

import functools
import inspect
import traceback
import typing
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

from ers.common import provenance as prov
from ers.common.confidence import make_confidence
from ers.common.config import ROOT, get_settings
from ers.common.envelope import make_envelope

AGENT_NOTE = ("Output is an Envelope: `result` plus `confidence` (0-1, computed from measured quantities), "
              "`needs_human` with `human_reason`, `provenance` (sources: document quotes, dataset rows, benchmarks, "
              "model runs) and `warnings`. If `needs_human` is true, ask a person before acting on the result, and "
              "cite `provenance` when you report numbers.")

INSTRUCTIONS = ("FirstPower, the Energization Risk Suite (ERS): specialist tools for long-lead equipment risk on data-center "
                "projects. Every tool returns an Envelope with confidence, needs_human and provenance. Respect "
                "needs_human (ask a person) and cite provenance. Spending actions always need human approval "
                "through approve_action; never claim an action is approved unless approve_action returned it.")


def resolve_history(history_ref: str | None) -> Path:
    """A world folder, its history folder or a CSV path; default: the configured demo world (seed 42)."""
    if history_ref:
        p = Path(history_ref)
        return p if p.is_absolute() else ROOT / p
    import os
    return Path(os.environ.get("ERS_GENERATED_DIR") or ROOT / get_settings().paths.generated) / "proj_42"


def error_envelope(specialist: str, tool: str, exc: BaseException) -> dict:
    env = make_envelope(
        specialist if specialist in ("extractor", "forecaster", "reliability", "simulator", "planner", "award")
        else "suite", tool, date.today(), {"error": f"{type(exc).__name__}: {exc}"[:1000]},
        make_confidence({"failed": 0.0}, "tool raised an exception"),
        [prov.model("ers-mcp", "1.0", note="error")], 1.0,
        force_human=f"tool error: {type(exc).__name__}: {str(exc)[:300]}",
        warnings=[traceback.format_exc(limit=3)[-800:]])
    return env.model_dump(mode="json")


def envelope_tool(specialist: str) -> Callable:
    """Decorator: run the tool, dump its Envelope to JSON, turn exceptions into a needs_human Envelope."""

    def deco(fn: Callable[..., Any]) -> Callable[..., dict]:
        @functools.wraps(fn)
        def wrapper(*args, **kwargs) -> dict:
            try:
                out = fn(*args, **kwargs)
                return out.model_dump(mode="json") if hasattr(out, "model_dump") else out
            except Exception as exc:  # the server must never crash on a bad call
                return error_envelope(specialist, fn.__name__, exc)

        hints = typing.get_type_hints(fn)          # resolve string annotations in the tool's own module
        sig = inspect.signature(fn)
        params = [p.replace(annotation=hints.get(p.name, p.annotation)) for p in sig.parameters.values()]
        wrapper.__signature__ = sig.replace(parameters=params, return_annotation=dict)
        wrapper.__annotations__ = {**{k: v for k, v in hints.items() if k != "return"}, "return": dict}
        del wrapper.__wrapped__                    # tools are introspected through the wrapper's signature
        wrapper.__doc__ = (fn.__doc__ or "").strip() + "\n\n" + AGENT_NOTE
        return wrapper

    return deco


def make_server(name: str, register: list[Callable[[MCPServer], None]]) -> MCPServer:
    server = MCPServer(name=name, instructions=INSTRUCTIONS, version="0.1.0")
    for r in register:
        r(server)
    return server
