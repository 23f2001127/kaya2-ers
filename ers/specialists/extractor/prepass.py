"""Deterministic pre-pass (T3.1.1, MD §7.1 step 1).

Whitespace normalization with an offset map back to the original text, regex candidates for item tags, PO numbers
and PO lines, transcript timestamps, and date-like strings (dateparser, with the message date as relative base).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime

TAG_RE = re.compile(r"\b[A-Z]{2,4}-[A-Z]-\d{2}\b")
PO_RE = re.compile(r"\bPO-\d{3,6}\b")
PO_LINE_RE = re.compile(r"\b(?:line\s+(\d+)\s+of\s+(PO-\d{3,6})|(PO-\d{3,6})\s+line\s+(\d+))\b", re.IGNORECASE)
STAMP_RE = re.compile(r"\[(\d{2}:\d{2})\]")
WS_RE = re.compile(r"\s+")


@dataclass
class Normalized:
    text: str
    offsets: list[int]           # offsets[i] = index in the original of normalized char i

    def to_original(self, start: int, end: int) -> tuple[int, int]:
        if end <= start:
            return self.offsets[start], self.offsets[start]
        return self.offsets[start], self.offsets[end - 1] + 1


def normalize(text: str) -> Normalized:
    """Collapse whitespace runs to one space (and unify quotes/dashes), keeping an offset map."""
    out, offs = [], []
    prev_space = True
    for i, ch in enumerate(text):
        if ch.isspace():
            if not prev_space:
                out.append(" ")
                offs.append(i)
            prev_space = True
            continue
        out.append({"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-"}.get(ch, ch))
        offs.append(i)
        prev_space = False
    if out and out[-1] == " ":
        out.pop()
        offs.pop()
    return Normalized("".join(out), offs)


@dataclass
class Prepass:
    tags: list[str] = field(default_factory=list)
    pos: list[str] = field(default_factory=list)
    po_lines: list[tuple[str, str]] = field(default_factory=list)   # (po_id, line)
    dates: list[tuple[str, str]] = field(default_factory=list)      # (text, ISO date)


def po_lines(text: str) -> list[tuple[str, str]]:
    out = []
    for m in PO_LINE_RE.finditer(text):
        if m.group(1):
            out.append((m.group(2).upper(), m.group(1)))
        else:
            out.append((m.group(3).upper(), m.group(4)))
    return out


def run(text: str, received_at: datetime | None = None, with_dates: bool = True) -> Prepass:
    pp = Prepass(tags=sorted(set(TAG_RE.findall(text))), pos=sorted(set(PO_RE.findall(text))), po_lines=po_lines(text))
    if with_dates:
        try:
            from dateparser.search import search_dates
            settings = {"PREFER_DATES_FROM": "future", "RETURN_AS_TIMEZONE_AWARE": False}
            if received_at is not None:
                settings["RELATIVE_BASE"] = received_at.replace(tzinfo=None)
            found = search_dates(text, languages=["en"], settings=settings) or []
            pp.dates = [(s, d.date().isoformat()) for s, d in found if len(s) > 3][:40]
        except Exception:  # dateparser is a hint only; the LLM and the rules resolve dates
            pp.dates = []
    return pp


def timestamp_before(text: str, pos: int) -> str | None:
    """Transcript `[mm:ss]` stamp of the line containing `pos`."""
    line_start = text.rfind("\n", 0, pos) + 1
    stamps = list(STAMP_RE.finditer(text, line_start, pos + 1))
    if stamps:
        return stamps[-1].group(1)
    m2 = STAMP_RE.search(text, line_start)
    return m2.group(1) if m2 and m2.start() <= pos + 200 else None


def line_number(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1
