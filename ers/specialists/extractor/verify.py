"""Anti-hallucination guard and date checks (T3.1.3, MD §7.1 steps 3–4).

A quote is kept only if it occurs in the document: exact after whitespace normalization, or rapidfuzz
partial_ratio ≥ 98 with the aligned span located. Dates: deterministic rules re-resolve relative and vague phrases
(end of month → last business day, mid-month → the 15th, "N weeks from next Monday", ...); the LLM's ISO date is
used only when no rule applies, and it must parse.
"""

from __future__ import annotations

import calendar
import re
from datetime import date, timedelta

from rapidfuzz import fuzz

from ers.common.dates import last_business_day_of_month
from ers.specialists.extractor.prepass import normalize

FUZZY_MIN = 98.0
MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}
NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
       "eleven": 11, "twelve": 12}


def verify_quote(doc_text: str, quote: str) -> tuple[tuple[int, int], bool] | None:
    """((start, end) in the original text, exact?) or None if the quote is not in the document."""
    if not quote or not quote.strip():
        return None
    nd, nq = normalize(doc_text), normalize(quote)
    if not nq.text:
        return None
    k = nd.text.find(nq.text)
    if k >= 0:
        return nd.to_original(k, k + len(nq.text)), True
    if len(nq.text) < 12:
        return None
    al = fuzz.partial_ratio_alignment(nq.text, nd.text)
    if al is None or al.score < FUZZY_MIN:
        return None
    return nd.to_original(al.dest_start, al.dest_end), False


def _num(s: str) -> int | None:
    s = s.lower()
    return int(s) if s.isdigit() else NUM.get(s)


def _month_year(month: str, year: str | None, base: date) -> tuple[int, int]:
    mo = MONTHS[month.lower()]
    if year:
        return int(year), mo
    y = base.year
    return (y + 1, mo) if mo < base.month else (y, mo)


def resolve_rule(date_text: str | None, base: date) -> tuple[date, str, str] | None:
    """(date, resolution, rule) for relative/vague phrases; None if no rule applies."""
    if not date_text:
        return None
    t = date_text.strip().lower().rstrip(".")
    if m := re.fullmatch(r"in (\w+) days?", t):
        n = _num(m.group(1))
        if n is not None:
            return base + timedelta(days=n), "RELATIVE_RESOLVED", "in N days → as_of + N"
    if m := re.fullmatch(r"(\w+) weeks? from (today|now)", t):
        n = _num(m.group(1))
        if n is not None:
            return base + timedelta(days=7 * n), "RELATIVE_RESOLVED", "N weeks from today → + 7N days"
    if m := re.fullmatch(r"(\w+) weeks? from next monday", t):
        n = _num(m.group(1))
        if n is not None:
            monday = base + timedelta(days=(7 - base.weekday()) % 7 or 7)
            return monday + timedelta(days=7 * n), "RELATIVE_RESOLVED", "N weeks from next Monday"
    if t in ("next week",):
        monday = base + timedelta(days=(7 - base.weekday()) % 7 or 7)
        return monday + timedelta(days=4), "VAGUE_RESOLVED", "next week → Friday of next week"
    if t in ("end of the month", "end of month", "the end of the month", "end of this month"):
        return last_business_day_of_month(base.year, base.month), "VAGUE_RESOLVED", "end of month → last business day"
    if t in ("end of next month", "the end of next month"):
        y, mo = (base.year + (base.month == 12), base.month % 12 + 1)
        return last_business_day_of_month(y, mo), "VAGUE_RESOLVED", "end of month → last business day"
    if m := re.fullmatch(r"(?:the )?end of (" + "|".join(MONTHS) + r")(?:,? (\d{4}))?", t):
        y, mo = _month_year(m.group(1), m.group(2), base)
        return last_business_day_of_month(y, mo), "VAGUE_RESOLVED", "end of month → last business day"
    if m := re.fullmatch(r"(?:mid-|middle of |mid )(" + "|".join(MONTHS) + r")(?:,? (\d{4}))?", t):
        y, mo = _month_year(m.group(1), m.group(2), base)
        return date(y, mo, 15), "VAGUE_RESOLVED", "mid-month → the 15th"
    return None


def parse_iso(s: str | None) -> date | None:
    if not s:
        return None
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        return None
