"""One way to build an `Envelope`, so every specialist reports confidence and hand-off the same way."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import date
from typing import Any

from ers import __version__
from ers.common.confidence import decide_human
from ers.common.provenance import dedupe
from ers.schema.envelope import Confidence, Envelope, LLMUsage, Provenance, SpecialistName


def make_envelope(
    specialist: SpecialistName,
    tool: str,
    as_of: date,
    result: Any,
    confidence: Confidence,
    provenance: Sequence[Provenance],
    threshold: float,
    *,
    extra_human_reasons: list[str] | None = None,
    force_human: str | None = None,
    warnings: list[str] | None = None,
    llm_usage: LLMUsage | None = None,
    seed: int | None = None,
    model_version: str | None = None,
    request_id: str | None = None,
) -> Envelope:
    reasons = list(extra_human_reasons or [])
    if force_human:
        reasons.insert(0, force_human)
    needs_human, why = decide_human(confidence, threshold, reasons)
    version = f"ers-{__version__}" + (f"+{model_version}" if model_version else "")
    return Envelope(
        specialist=specialist, tool=tool, version=version, request_id=request_id or str(uuid.uuid4()),
        as_of=as_of, result=result, confidence=confidence, provenance=dedupe(provenance, limit=50),
        needs_human=needs_human, human_reason=why, warnings=list(warnings or []), llm_usage=llm_usage, seed=seed,
    )
