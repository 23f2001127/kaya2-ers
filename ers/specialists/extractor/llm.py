"""LLM structured extraction (T3.1.2, MD §7.1 step 2) and its offline test double (T3.1.7).

Claude via the Anthropic Python SDK: `client.beta.messages.parse(..., output_format=LLMExtractionBatch)` returns a
Pydantic-validated batch. The system prompt is a constant (cacheable); the registry summary and the document go in
the user message. Server-side refusal fallbacks are enabled for models that support them. Nothing the model says is
trusted as fact: every quote is verified against the document and every date re-checked downstream.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

from pydantic import BaseModel, Field

from ers.common.config import get_settings
from ers.schema import Document, LLMUsage
from ers.specialists.extractor.prepass import Prepass

StageName = Literal["SUBMITTAL_PREP", "SUBMITTAL_REVIEW", "RELEASE", "FABRICATION", "FAT", "SHIPPING", "ON_SITE"]

# models that accept the server-side refusal fallback (the API's "default" routing)
FALLBACK_MODELS = ("claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5", "claude-fable-5-2", "claude-fable-5-1")
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class LLMStatement(BaseModel):
    quote: str = Field(description="The statement copied VERBATIM from the document (one or two sentences).")
    event_type: Literal["PROMISE", "STATUS"] = Field(
        description="PROMISE = a commitment to a future date; STATUS = a report of something that happened or a "
                    "statement that a previous date no longer holds.")
    stage: StageName = Field(description="The milestone the statement is about.")
    item_ref_text: str = Field(description="How the document refers to the equipment, exactly as written (a tag, "
                                           "'line 2 of PO-40171', a description, or 'the unit').")
    date_text: str | None = Field(description="The date exactly as written, or null if no date is stated.")
    resolved_date: str | None = Field(description="ISO date YYYY-MM-DD for date_text, using the message date for "
                                                  "relative phrases; null if not resolvable.")
    date_resolution: Literal["EXPLICIT", "RELATIVE_RESOLVED", "VAGUE_RESOLVED", "UNRESOLVED"]
    conditional: bool = Field(description="True if the commitment depends on a condition ('if drawings are "
                                          "approved by Friday').")
    retraction: bool = Field(description="True if the statement withdraws an earlier date without a new one.")


class LLMExtractionBatch(BaseModel):
    statements: list[LLMStatement]


SYSTEM_PROMPT = """You extract schedule evidence from vendor communications about long-lead electrical and \
mechanical equipment for a data-center construction project (switchgear, transformers, generators, UPS, chillers, \
busway).

Extract every statement in the document that commits to, reports, or withdraws a date for a procurement milestone \
of a specific piece of equipment. Milestones: SUBMITTAL_PREP (shop drawings / submittals sent), SUBMITTAL_REVIEW \
(review or approval), RELEASE (released for fabrication), FABRICATION (factory build, ship-ready), FAT (factory \
acceptance test), SHIPPING (shipment / dispatch), ON_SITE (delivery to site).

Rules:
- Copy each quote verbatim from the document: same words, same punctuation. Never paraphrase or merge sentences \
that are apart in the text.
- Give the date exactly as written in date_text and its ISO form in resolved_date. Use EXPLICIT for a calendar \
date, RELATIVE_RESOLVED for phrases like "in 10 days" or "three weeks from next Monday" (resolve them from the \
message date), VAGUE_RESOLVED for "end of March" (last business day of the month) or "mid-March" (the 15th), and \
UNRESOLVED when no date can be determined.
- Never infer a date that is not stated. If a statement has no date, set date_text and resolved_date to null.
- Mark conditional commitments with conditional=true and withdrawals of an earlier date with retraction=true.
- Ignore pleasantries, general chatter, meeting logistics and dates that are not milestone commitments \
(for example "I will call you on Tuesday").
- When nothing qualifies, return an empty list. Output nothing rather than guess."""


def render_user_prompt(doc: Document, registry_summary: str, pp: Prepass) -> str:
    hints = []
    if pp.tags:
        hints.append("tags seen: " + ", ".join(pp.tags))
    if pp.po_lines:
        hints.append("PO lines seen: " + ", ".join(f"{po} line {ln}" for po, ln in pp.po_lines))
    return (f"Equipment register (for reference only; quote from the document, not from here):\n"
            f"{registry_summary}\n\n"
            f"Message date: {doc.received_at.date().isoformat()} ({doc.received_at:%A})\n"
            f"Document kind: {doc.kind}\n" + ("\n".join(hints) + "\n" if hints else "") +
            f"\n<document id=\"{doc.doc_id}\">\n{doc.text}\n</document>")


class ExtractionLLM(Protocol):
    model: str

    def extract(self, doc: Document, registry_summary: str, pp: Prepass) -> tuple[LLMExtractionBatch, LLMUsage]: ...


class LLMRefusal(Exception):
    pass


def estimate_cost(model: str, usage) -> float:
    prices = get_settings().llm.model_dump().get("prices", {}).get(model)
    if not prices:
        return 0.0
    pin, pout = float(prices["input"]), float(prices["output"])
    inp = getattr(usage, "input_tokens", 0) or 0
    cw = getattr(usage, "cache_creation_input_tokens", 0) or 0
    cr = getattr(usage, "cache_read_input_tokens", 0) or 0
    out = getattr(usage, "output_tokens", 0) or 0
    return (inp * pin + cw * pin * 1.25 + cr * pin * 0.1 + out * pout) / 1e6


@dataclass
class ClaudeLLM:
    model: str = ""
    max_tokens: int = 16000

    def __post_init__(self) -> None:
        import anthropic
        self.model = self.model or get_settings().llm_model
        self.client = anthropic.Anthropic()

    def extract(self, doc: Document, registry_summary: str, pp: Prepass) -> tuple[LLMExtractionBatch, LLMUsage]:
        kwargs = {}
        if self.model in FALLBACK_MODELS:
            kwargs = {"betas": [FALLBACK_BETA], "fallbacks": "default"}
        resp = self.client.beta.messages.parse(
            model=self.model, max_tokens=self.max_tokens,
            system=[{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": render_user_prompt(doc, registry_summary, pp)}],
            output_format=LLMExtractionBatch, **kwargs)
        u = resp.usage
        usage = LLMUsage(model=resp.model, input_tokens=int((u.input_tokens or 0) + (u.cache_read_input_tokens or 0)
                                                             + (u.cache_creation_input_tokens or 0)),
                         output_tokens=int(u.output_tokens or 0), est_cost_usd=estimate_cost(self.model, u))
        if resp.stop_reason == "refusal":
            raise LLMRefusal(f"{doc.doc_id}: model declined ({getattr(resp.stop_details, 'category', None)})")
        if resp.parsed_output is None:
            raise ValueError(f"{doc.doc_id}: no parsed output (stop_reason={resp.stop_reason})")
        return resp.parsed_output, usage


@dataclass
class FakeLLM:
    """Offline test double: returns given statements per document (e.g. built from generator labels in tests).

    `extra` lets a test inject statements (such as a hallucinated quote) to exercise the guards.
    """

    by_doc: Mapping[str, Sequence[LLMStatement]]
    model: str = "fake-llm"
    fail_docs: frozenset[str] = frozenset()

    @classmethod
    def from_labels(cls, rows: Sequence[Mapping], **kw) -> FakeLLM:
        out: dict[str, list[LLMStatement]] = {}
        for r in rows:
            out[r["doc_id"]] = [LLMStatement(
                quote=lab["quote"], event_type=lab.get("event_type", "PROMISE"), stage=lab["stage"],
                item_ref_text=lab["quote"], date_text=lab.get("date_text"), resolved_date=lab.get("promised_date"),
                date_resolution=lab.get("date_resolution", "EXPLICIT"),
                conditional="CONDITIONAL" in lab.get("flags", []), retraction="RETRACTION" in lab.get("flags", []))
                for lab in r["labels"]]
        return cls(out, **kw)

    def extract(self, doc: Document, registry_summary: str, pp: Prepass) -> tuple[LLMExtractionBatch, LLMUsage]:
        if doc.doc_id in self.fail_docs:
            raise ConnectionError(f"simulated API failure for {doc.doc_id}")
        return (LLMExtractionBatch(statements=list(self.by_doc.get(doc.doc_id, []))),
                LLMUsage(model=self.model, input_tokens=len(doc.text) // 4, output_tokens=50))
