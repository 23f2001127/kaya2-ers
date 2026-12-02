"""Record linking (T3.1.4, MD §7.1 step 5).

    score = 1.00 exact tag | 0.95 PO number + line | 0.6·fuzzy(description) + 0.2·[vendor] + 0.2·[hall]
            (+0.1 VENDOR_CONTEXT when the sender's vendor has the item, +0.1 THREAD_CONTEXT when the item was
             referenced earlier in the same thread; fuzzy = rapidfuzz token_set_ratio / 100)
    link_confidence = clip(top1 · (top1 − top2) / 0.15, 0, 1), capped at top1
    AMBIGUOUS_LINK if top1 < 0.6 or margin < 0.15
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from rapidfuzz import fuzz

from ers.common.config import get_settings
from ers.schema import LinkResult
from ers.specialists.extractor.prepass import TAG_RE, po_lines
from ers.specialists.extractor.registry import Registry

HALL_RE = re.compile(r"\b(Hall-[A-Z]|Campus)\b")
THREAD_WORDS = re.compile(r"\b(the|that|this) (unit|item|one|equipment)\b", re.IGNORECASE)


def score_candidates(text: str, reg: Registry, sender_vendor: str | None = None,
                     thread_items: Iterable[str] = ()) -> tuple[list[tuple[str, float]], list[str]]:
    methods: list[str] = []
    scores: dict[str, float] = {}
    tags = [t for t in TAG_RE.findall(text) if t in reg.by_tag]
    for t in tags:
        scores[t] = 1.0
    if tags:
        methods.append("EXACT_TAG")
    for po, line in po_lines(text):
        it = reg.by_po_line.get((po, line))
        if it is not None:
            scores[it.item_id] = max(scores.get(it.item_id, 0.0), 0.95)
            if "PO_LINE" not in methods:
                methods.append("PO_LINE")
    thread_items = [i for i in thread_items if i in reg.by_tag]
    if not scores:
        halls = set(HALL_RE.findall(text))
        clean = TAG_RE.sub(" ", text)
        for it in reg.items:
            s = 0.6 * fuzz.token_set_ratio(clean.lower(), it.description.lower()) / 100.0
            s += 0.2 * (sender_vendor is not None and it.vendor_id == sender_vendor)
            s += 0.2 * (str(it.attributes.get("hall", "")) in halls)
            if s > 0.3:
                scores[it.item_id] = s
        if scores:
            methods.append("FUZZY_DESCRIPTION")
        if sender_vendor:
            mine = [i for i in scores if reg.by_tag[i].vendor_id == sender_vendor]
            if mine:
                for i in mine:
                    scores[i] += 0.1
                methods.append("VENDOR_CONTEXT")
        if thread_items and (THREAD_WORDS.search(text) or not scores):
            for i in thread_items:
                scores[i] = min(1.0, max(scores.get(i, 0.0), 0.6) + 0.1)
            methods.append("THREAD_CONTEXT")
    ranked = sorted(((i, round(min(s, 1.0), 4)) for i, s in scores.items()), key=lambda x: (-x[1], x[0]))
    return ranked[:5], methods


def link_confidence(ranked: list[tuple[str, float]]) -> tuple[float, float, float]:
    if not ranked:
        return 0.0, 0.0, 0.0
    top1 = ranked[0][1]
    top2 = ranked[1][1] if len(ranked) > 1 else 0.0
    conf = min(max(top1 * (top1 - top2) / 0.15, 0.0), 1.0)
    return min(conf, top1), top1, top1 - top2


def link(text: str, reg: Registry, sender_vendor: str | None = None, thread_items: Iterable[str] = ()
         ) -> tuple[LinkResult, bool]:
    """(LinkResult, ambiguous?)."""
    th = get_settings().thresholds
    ranked, methods = score_candidates(text, reg, sender_vendor, thread_items)
    conf, top1, margin = link_confidence(ranked)
    ambiguous = (not ranked) or top1 < th.extractor_link_min_top1 or margin < th.extractor_link_min_margin
    return LinkResult(candidates=ranked, method=methods, link_confidence=conf), ambiguous
