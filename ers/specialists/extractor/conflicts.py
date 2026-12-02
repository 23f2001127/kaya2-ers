"""Conflict detection (T3.1.5, MD §7.1 step 6): same (item, stage), different documents within 7 days, dates more
than 7 days apart → both flagged CONFLICT. Neither is discarded."""

from __future__ import annotations

from collections.abc import Sequence

from ers.schema import PromiseEvent

WINDOW_DAYS = 7
GAP_DAYS = 7


def flag_conflicts(events: Sequence[PromiseEvent]) -> list[PromiseEvent]:
    out = list(events)
    hit: set[int] = set()
    for i, a in enumerate(out):
        for j in range(i + 1, len(out)):
            b = out[j]
            if (a.item_id is None or a.item_id != b.item_id or a.stage != b.stage or a.doc_id == b.doc_id
                    or a.promised_date is None or b.promised_date is None
                    or "RETRACTION" in a.flags or "RETRACTION" in b.flags):
                continue
            if abs((a.stated_at - b.stated_at).days) <= WINDOW_DAYS and \
                    abs((a.promised_date - b.promised_date).days) > GAP_DAYS:
                hit.update((i, j))
    for k in hit:
        if "CONFLICT" not in out[k].flags:
            out[k] = out[k].model_copy(update={"flags": [*out[k].flags, "CONFLICT"]})
    return out
