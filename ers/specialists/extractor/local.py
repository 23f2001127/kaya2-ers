"""Free extraction backends: a local model through Ollama, and a no-model rule extractor.

* `OllamaLLM` calls a model served on this machine (default `qwen2.5:3b`, ~2 GB, fits a 4 GB GPU) through Ollama's
  native REST API with the same JSON schema as the cloud backend (`format=<schema>`, temperature 0). Nothing leaves
  the machine and nothing is billed.
* `RuleLLM` needs no model at all: sentence segmentation, a stage vocabulary, a date grammar (explicit, relative,
  vague) and condition / retraction / status markers. It is the offline baseline and the CI default. On the
  template-rendered synthetic documents its scores are optimistic; free text needs a language model.

Both return the same `LLMExtractionBatch`, so quote verification, date rules, linking and conflicts downstream are
identical for every backend.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import date

from ers.schema import Document, LLMUsage
from ers.specialists.extractor.llm import SYSTEM_PROMPT, LLMExtractionBatch, LLMStatement, render_user_prompt
from ers.specialists.extractor.prepass import Prepass
from ers.specialists.extractor.verify import MONTHS, resolve_rule

DEFAULT_OLLAMA_MODEL = "qwen2.5:3b"


def ollama_host() -> str:
    return os.environ.get("OLLAMA_HOST", "http://localhost:11434").rstrip("/")


def ollama_available(model: str | None = None, timeout: float = 1.5) -> bool:
    try:
        with urllib.request.urlopen(f"{ollama_host()}/api/tags", timeout=timeout) as r:
            tags = json.loads(r.read())
    except (urllib.error.URLError, OSError, ValueError):
        return False
    if model is None:
        return True
    names = {m.get("name", "") for m in tags.get("models", [])}
    return model in names or f"{model}:latest" in names


@dataclass
class OllamaLLM:
    model: str = ""
    num_ctx: int = 8192
    timeout_s: float = 600.0

    def __post_init__(self) -> None:
        self.model = self.model or os.environ.get("ERS_LOCAL_MODEL", DEFAULT_OLLAMA_MODEL)

    def extract(self, doc: Document, registry_summary: str, pp: Prepass) -> tuple[LLMExtractionBatch, LLMUsage]:
        body = {
            "model": self.model, "stream": False,
            "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                         {"role": "user", "content": render_user_prompt(doc, registry_summary, pp)}],
            "format": LLMExtractionBatch.model_json_schema(),
            "options": {"temperature": 0, "num_ctx": self.num_ctx, "seed": 0},
        }
        req = urllib.request.Request(f"{ollama_host()}/api/chat", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=self.timeout_s) as r:
            out = json.loads(r.read())
        batch = LLMExtractionBatch.model_validate_json(out["message"]["content"])
        usage = LLMUsage(model=f"ollama:{self.model}", input_tokens=int(out.get("prompt_eval_count", 0)),
                         output_tokens=int(out.get("eval_count", 0)), est_cost_usd=0.0)
        return batch, usage


# ------------------------------------------------------------------------------------------------ rules
_M = "|".join(m.capitalize() for m in MONTHS)
_WD = r"(?:(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),\s+)?"
DATE_PATTERNS = [
    re.compile(rf"\b{_WD}(?:{_M})\s+\d{{1,2}},\s+\d{{4}}\b"),            # Sunday, March 14, 2027
    re.compile(rf"\b{_WD}\d{{1,2}}\s+(?:{_M})\s+\d{{4}}\b"),             # 14 March 2027
    re.compile(r"\b\d{4}-\d{2}-\d{2}\b"),                                 # 2027-03-14
    re.compile(rf"\b(?:the\s+)?end\s+of\s+(?:{_M})(?:\s+\d{{4}})?\b", re.I),
    re.compile(rf"\bmid-(?:{_M})(?:\s+\d{{4}})?\b", re.I),
    re.compile(r"\b(?:the\s+)?end\s+of\s+(?:the|this|next)\s+month\b", re.I),
    re.compile(r"\bin\s+\w+\s+days?\b", re.I),
    re.compile(r"\b\w+\s+weeks?\s+from\s+(?:today|now|next\s+Monday)\b", re.I),
    re.compile(rf"\b{_WD}(?:{_M})\s+\d{{1,2}}\b(?!,\s*\d)"),              # March 14 (no year)
]
STAGES = [  # (stage, pattern) — first match in this order wins
    ("FAT", re.compile(r"\b(?:FAT|factory acceptance|witness test)", re.I)),
    ("SUBMITTAL_REVIEW", re.compile(r"\b(?:approv\w*|review comments|returned approved)\b", re.I)),
    ("SUBMITTAL_PREP", re.compile(r"\b(?:submittal|shop drawings?|drawings?)\b", re.I)),
    ("RELEASE", re.compile(r"\breleased? (?:for|to) (?:fabrication|production|manufactur\w*)\b", re.I)),
    ("SHIPPING", re.compile(r"\b(?:ship(?:s|ped|ping|ment)?|dispatch\w*|leave[s]? the factory)\b", re.I)),
    ("ON_SITE", re.compile(r"\b(?:deliver\w*|arrival|arrive[sd]?|on site|to site|on-site)\b", re.I)),
    ("FABRICATION", re.compile(r"\b(?:fabricat\w*|production|ship-ready|manufactur\w*)\b", re.I)),
]
CONDITIONAL = re.compile(r"^\s*(?:if|provided|assuming|subject to|as long as|unless)\b|\bprovided that\b", re.I)
RETRACTION = re.compile(r"\b(?:disregard|no longer holds?|withdraw\w*|cannot (?:confirm|hold)|"
                        r"revised date will follow|confirm a new date)\b", re.I)
STATUS = re.compile(r"\b(?:was|were|has been|have been)\s+(?:\w+\s+){0,2}(?:on|completed|issued|sent|delivered)\b|"
                    r"\bpassed\b|\bwas completed\b", re.I)
ITEM_REF = re.compile(r"\b[A-Z]{2,4}-[A-Z]-\d{2}\b|\bPO-\d{3,6}\b|\b(?:the|that|this) (?:unit|item|equipment)\b",
                      re.I)
SPEAKER = re.compile(r"^\s*\[\d{2}:\d{2}\]\s*[^:]{1,60}:\s*")
SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"'])")


def _sentences(text: str) -> list[str]:
    out = []
    for line in text.splitlines():
        line = SPEAKER.sub("", line).strip()
        if not line or line.startswith(("From:", "To:", "Date:", "Subject:", "--", "Re:", "Ref:")):
            continue
        out += [s.strip() for s in SENT_SPLIT.split(line) if s.strip()]
    return out


def _parse_explicit(s: str, base: date) -> date | None:
    from datetime import datetime
    t = re.sub(r"^(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),\s+", "", s.strip())
    for fmt in ("%B %d, %Y", "%d %B %Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(t, fmt).date()
        except ValueError:
            pass
    try:
        d = datetime.strptime(f"{t} {base.year}", "%B %d %Y").date()
        return d if d >= base else d.replace(year=base.year + 1)
    except ValueError:
        return None


def rule_statement(sentence: str, base: date) -> LLMStatement | None:
    if sentence.endswith("?"):
        return None
    stage = next((st for st, rx in STAGES if rx.search(sentence)), None)
    if stage is None or not ITEM_REF.search(sentence) and not re.search(r"\b(?:for|of|on)\b", sentence):
        return None
    retraction = bool(RETRACTION.search(sentence))
    dates = sorted((m.start(), m.group(0)) for rx in DATE_PATTERNS for m in rx.finditer(sentence))
    # drop dates nested inside a longer match (e.g. "March 14" inside "Sunday, March 14, 2027")
    clean: list[tuple[int, str]] = []
    for s, txt in dates:
        if any(s >= s2 and s + len(txt) <= s2 + len(t2) and (s, txt) != (s2, t2) for s2, t2 in dates):
            continue
        clean.append((s, txt))
    if not clean and not retraction:
        return None
    ref = ITEM_REF.search(sentence)
    conditional = bool(CONDITIONAL.search(sentence))
    date_text, resolved, resolution = None, None, "UNRESOLVED"
    if clean and not retraction:
        date_text = clean[-1][1]  # the commitment follows the condition: take the last date
        rule = resolve_rule(date_text, base)
        if rule is not None:
            resolved, resolution = rule[0].isoformat(), rule[1]
        else:
            d = _parse_explicit(date_text, base)
            if d is not None:
                resolved, resolution = d.isoformat(), "EXPLICIT"
    is_status = bool(STATUS.search(sentence)) and not conditional
    return LLMStatement(quote=sentence, event_type="STATUS" if (is_status or retraction) else "PROMISE",
                        stage=stage, item_ref_text=ref.group(0) if ref else sentence, date_text=date_text,
                        resolved_date=resolved, date_resolution=resolution, conditional=conditional,
                        retraction=retraction)


@dataclass
class RuleLLM:
    model: str = "rules-v1"

    def extract(self, doc: Document, registry_summary: str, pp: Prepass) -> tuple[LLMExtractionBatch, LLMUsage]:
        base = doc.received_at.date()
        stmts = [s for s in (rule_statement(x, base) for x in _sentences(doc.text)) if s is not None]
        return LLMExtractionBatch(statements=stmts), LLMUsage(model=self.model)


def get_llm(backend: str | None = None):
    """Backend by name (or ERS_LLM_BACKEND): 'ollama', 'rules', 'anthropic' (opt-in, paid), or 'auto' (default):
    the local model if Ollama is running with it, otherwise the rule extractor."""
    from ers.common.config import get_settings
    name = (backend or os.environ.get("ERS_LLM_BACKEND") or get_settings().llm.model_dump().get("backend", "auto"))
    name = name.lower()
    if name == "anthropic":
        from ers.specialists.extractor.llm import ClaudeLLM
        return ClaudeLLM()
    if name == "rules":
        return RuleLLM()
    if name == "ollama":
        return OllamaLLM()
    local = OllamaLLM()
    return local if ollama_available(local.model) else RuleLLM()
