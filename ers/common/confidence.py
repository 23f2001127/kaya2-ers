"""Computed confidence (golden rule 3): a product of measured components, never self-reported."""

from __future__ import annotations

from collections.abc import Mapping

from ers.schema.envelope import Confidence


def clamp01(x: float) -> float:
    return float(min(1.0, max(0.0, x)))


def make_confidence(components: Mapping[str, float], basis: str) -> Confidence:
    score = 1.0
    comps = {}
    for k, v in components.items():
        v = clamp01(float(v))
        comps[k] = round(v, 6)
        score *= v
    return Confidence(score=clamp01(score), basis=basis, components=comps)


def decide_human(conf: Confidence, threshold: float, extra_reasons: list[str] | None = None
                 ) -> tuple[bool, str | None]:
    reasons = list(extra_reasons or [])
    if conf.score < threshold:
        reasons.insert(0, f"confidence {conf.score:.2f} below threshold {threshold:.2f} ({conf.basis})")
    return (bool(reasons), "; ".join(reasons) if reasons else None)
