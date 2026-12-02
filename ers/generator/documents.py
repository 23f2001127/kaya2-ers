"""Render promise and status events into emails, call transcripts and vendor letters (T2.7–T2.8).

Every statement is rendered to a sentence first. That exact sentence is the truth label's quote and is inserted
verbatim into the document, so `label.quote in document.text` always holds (asserted).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

import numpy as np
import yaml
from jinja2 import Environment, StrictUndefined

from ers.common.config import ROOT
from ers.common.dates import last_business_day_of_month
from ers.generator.model import FOOTER, SYNTH, PromiseT, VendorT
from ers.schema import Document, Stage

TEMPLATE_PATH = ROOT / "data" / "templates" / "templates.yaml"
PM_NAME = f"Owner PM {SYNTH}"
PM_EMAIL = "pm@owner-campus.example"
_NUM_WORDS = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight",
              9: "nine", 10: "ten", 11: "eleven", 12: "twelve"}


def load_templates(path=TEMPLATE_PATH) -> dict:
    return yaml.safe_load(open(path, encoding="utf-8"))


def count_templates(t: dict) -> int:
    n = 0
    for k, v in t.items():
        if k == "stage_phrase":
            continue
        n += sum(len(x) for x in v.values()) if isinstance(v, dict) else len(v)
    return n


@dataclass
class Stmt:
    kind: str                     # PROMISE | STATUS | CONDITIONAL | RETRACTION | CHATTER | QUESTION
    item: object | None = None    # schedule.ItemT
    stage: Stage | None = None
    date: date | None = None
    flags: list[str] = field(default_factory=list)
    ref_style: str = "tag"
    promise: PromiseT | None = None
    text: str = ""
    label: dict | None = None


@dataclass
class Msg:
    vendor: VendorT
    day: date
    kind: str                     # EMAIL | CALL_TRANSCRIPT | VENDOR_LETTER
    stmts: list[Stmt]
    role: str = "sales"           # sales | logistics | pm
    thread_id: str | None = None
    subject: str | None = None
    future: bool = False


class Renderer:
    def __init__(self, project_name: str, rng: np.random.Generator, templates: dict | None = None) -> None:
        self.t = templates or load_templates()
        self.env = Environment(undefined=StrictUndefined, autoescape=False, keep_trailing_newline=True)
        self.rng = rng
        self.project = project_name

    # ------------------------------------------------------------------ helpers
    def pick(self, seq):
        return seq[int(self.rng.integers(len(seq)))]

    def render(self, tpl: str, **kw) -> str:
        return self.env.from_string(tpl).render(**kw)

    @staticmethod
    def long_date(d: date) -> str:
        return f"{d:%B} {d.day}, {d.year}"

    def explicit(self, d: date) -> str:
        style = int(self.rng.integers(4))
        if style == 0:
            return self.long_date(d)
        if style == 1:
            return f"{d.day} {d:%B} {d.year}"
        if style == 2:
            return d.isoformat()
        return f"{d:%A}, {d:%B} {d.day}, {d.year}"

    def date_expr(self, m: date, p: date) -> tuple[str, date, str]:
        """(text, resolved date, resolution) for a commitment made on m about date p."""
        h = (p - m).days
        r = self.rng.random()
        if r < 0.25 and 7 <= h <= 120:
            style = int(self.rng.integers(3))
            if style == 0 and h <= 45:
                return f"in {h} days", m + timedelta(days=h), "RELATIVE_RESOLVED"
            if style == 1:
                n = max(1, round(h / 7))
                word = _NUM_WORDS.get(n, str(n))
                return f"{word} weeks from today" if n > 1 else "one week from today", \
                    m + timedelta(days=7 * n), "RELATIVE_RESOLVED"
            monday = m + timedelta(days=(7 - m.weekday()) % 7 or 7)
            n = max(1, round((p - monday).days / 7))
            word = _NUM_WORDS.get(n, str(n))
            return f"{word} {'week' if n == 1 else 'weeks'} from next Monday", monday + timedelta(days=7 * n), \
                "RELATIVE_RESOLVED"
        if r < 0.45 and h >= 20:
            year = f" {p.year}" if p.year != m.year else ""
            if self.rng.random() < 0.6:
                d = last_business_day_of_month(p.year, p.month)
                if d > m:
                    return f"the end of {p:%B}{year}", d, "VAGUE_RESOLVED"
            d = date(p.year, p.month, 15)
            if d > m:
                return f"mid-{p:%B}{year}", d, "VAGUE_RESOLVED"
        return self.explicit(p), p, "EXPLICIT"

    def ref_text(self, s: Stmt) -> str:
        it = s.item
        if s.ref_style == "thread":
            return self.pick(["the unit", "that unit"])
        if s.ref_style == "po" and it.po_id:
            return self.pick([f"line {it.po_line} of {it.po_id}", f"{it.po_id} line {it.po_line}"])
        if s.ref_style == "desc":
            return f"the {it.description} for {it.hall}"
        return it.tag

    # ------------------------------------------------------------------ statements
    def render_stmt(self, s: Stmt, msg: Msg) -> None:
        t = self.t
        m = msg.day
        if s.kind == "CHATTER":
            po = s.item.po_id if s.item is not None and s.item.po_id else "our open purchase order"
            s.text = self.render(self.pick(t["chatter"]), po=po, date=self.explicit(m + timedelta(days=int(
                self.rng.integers(5, 30)))))
            return
        ref = self.ref_text(s)
        cap = ref[0].upper() + ref[1:]
        if s.kind == "QUESTION":
            s.text = self.render(self.pick(t["question"]), ref=ref, Ref=cap)
            return
        stage_txt = self.pick(t["stage_phrase"][s.stage.value])
        if s.kind == "STATUS":
            txt = self.explicit(s.date)
            s.text = self.render(self.pick(t["status"][s.stage.value]), ref=ref, Ref=cap, date=txt)
            s.label = self._label(s, s.date, "EXPLICIT", txt, "STATUS")
            return
        if s.kind == "RETRACTION":
            s.text = self.render(self.pick(t["retraction"]), ref=ref, Ref=cap, stage=stage_txt)
            s.label = self._label(s, None, "UNRESOLVED", None, "PROMISE")
            return
        if s.date <= m:  # a commitment is always about the future of the message date
            s.date = m + timedelta(days=1)
        txt, resolved, res = self.date_expr(m, s.date)
        if s.kind == "CONDITIONAL":
            cond = self.explicit(m + timedelta(days=int(self.rng.integers(3, 15))))
            s.text = self.render(self.pick(t["conditional"]), ref=ref, Ref=cap, stage=stage_txt, date=txt,
                                 cond_date=cond)
        else:
            pool = t["spoken"] if msg.kind == "CALL_TRANSCRIPT" else t["promise"]
            s.text = self.render(self.pick(pool), ref=ref, Ref=cap, stage=stage_txt, date=txt)
        s.date = resolved
        if s.promise is not None:
            s.promise.stated_at = m
            s.promise.promised_date = resolved
            s.promise.horizon_days = float((resolved - m).days)
        s.label = self._label(s, resolved, res, txt, "PROMISE")

    def _label(self, s: Stmt, d: date | None, res: str, date_text: str | None, event_type: str) -> dict:
        return {"item_id": s.item.tag, "stage": s.stage.value, "event_type": event_type,
                "promised_date": d.isoformat() if d else None, "date_resolution": res, "date_text": date_text,
                "quote": s.text, "flags": sorted(s.flags), "ref_style": s.ref_style,
                "vendor_id": s.item.order.vendor_id or None}

    # ------------------------------------------------------------------ documents
    def contact(self, v: VendorT, role: str) -> tuple[str, str]:
        if role == "pm":
            return PM_NAME, PM_EMAIL
        if role == "logistics":
            return f"Logistics Coordinator {v.letter}2 {SYNTH}", f"logistics@{v.domain}"
        return f"Sales Rep {v.letter}1 {SYNTH}", f"sales@{v.domain}"

    def render_msg(self, msg: Msg, doc_id: str, source_path: str) -> tuple[Document, list[dict]]:
        for s in msg.stmts:
            self.render_stmt(s, msg)
        v = msg.vendor
        sender, email = self.contact(v, msg.role)
        hour, minute = int(self.rng.integers(7, 18)), int(self.rng.integers(0, 60))
        ts = datetime(msg.day.year, msg.day.month, msg.day.day, hour, minute)
        common = dict(project=self.project, vendor=v.display_name, sender=sender, sender_email=email, pm=PM_NAME,
                      pm_email=PM_EMAIL, pm_first="team", footer=FOOTER, date_long=self.long_date(msg.day),
                      date_header=f"{ts:%a}, {ts.day:02d} {ts:%b} {ts.year} {ts:%H:%M}:00 -0600",
                      cc=f"logistics@{v.domain}")
        tags = sorted({s.item.tag for s in msg.stmts if s.item is not None and s.ref_style != "thread"})
        if msg.kind == "CALL_TRANSCRIPT":
            body = self._transcript_body(msg, sender)
            text = self.render(self.pick(self.t["transcript_wrapper"]), body=body, **common)
            subject = None
        elif msg.kind == "VENDOR_LETTER":
            pos = sorted({s.item.po_id for s in msg.stmts if s.item is not None and s.item.po_id})
            body = "\n\n".join(s.text for s in msg.stmts)
            text = self.render(self.pick(self.t["letter_wrapper"]), body=body,
                               po_ref=f" ({', '.join(pos)})" if pos else "", **common)
            subject = None
        else:
            subject = msg.subject or self.pick([
                f"Status update: {', '.join(tags[:3])}" if tags else f"Status update from {v.display_name}",
                f"{self.project}: weekly equipment update", f"Schedule update - {v.display_name}"])
            body = "\n\n".join(s.text for s in msg.stmts) if self.rng.random() < 0.6 else \
                " ".join(s.text for s in msg.stmts)
            if msg.role == "pm":
                common.update(sender=PM_NAME, sender_email=PM_EMAIL, pm=sender, pm_email=email)
            text = self.render(self.pick(self.t["email_wrapper"]), body=body, subject=subject, **common)
        labels = []
        for s in msg.stmts:
            if s.label is not None:
                assert s.text in text, f"label quote not in document {doc_id}: {s.text!r}"
                labels.append(s.label)
        doc = Document(doc_id=doc_id, kind=msg.kind, received_at=ts, sender=email if msg.role != "pm" else PM_EMAIL,
                       subject=subject, text=text, source_path=source_path, thread_id=msg.thread_id)
        return doc, labels

    def _transcript_body(self, msg: Msg, rep: str) -> str:
        t = 0
        lines = [f"[00:00] {PM_NAME}: Thanks for joining. Can we run through the open items?"]
        for s in msg.stmts:
            t += int(self.rng.integers(6, 40))
            if s.kind in ("PROMISE", "CONDITIONAL", "RETRACTION", "STATUS") and s.item is not None:
                lines.append(f"[{t // 60:02d}:{t % 60:02d}] {PM_NAME}: What about {s.item.tag}?")
                t += int(self.rng.integers(3, 12))
            lines.append(f"[{t // 60:02d}:{t % 60:02d}] {rep}: {s.text}")
            t += int(self.rng.integers(4, 15))
            lines.append(f"[{t // 60:02d}:{t % 60:02d}] {PM_NAME}: Okay, noted.")
        return "\n".join(lines)


# ---------------------------------------------------------------------- assembling messages
def unique_desc(items) -> set[str]:
    seen: dict[tuple[str, str], int] = {}
    for it in items:
        seen[(it.description, it.hall)] = seen.get((it.description, it.hall), 0) + 1
    return {it.tag for it in items if seen[(it.description, it.hall)] == 1}


def build_messages(events: list[Stmt], vendors: dict[str, VendorT], items, rng: np.random.Generator,
                   window: tuple[date, date], as_of: date, n_chatter_docs: int) -> list[Msg]:
    """Group statements into documents and add variation: threads, conflicts, retractions, chatter."""
    uniq = unique_desc(items)
    for s in events:
        r = rng.random()
        if r < 0.2 and s.item.po_id:
            s.ref_style = "po"
        elif r < 0.32 and s.item.tag in uniq:
            s.ref_style = "desc"
    groups: dict[tuple[str, str], list[Stmt]] = {}
    for s in events:
        d = s.promise.stated_at if s.promise is not None else s.date
        key = (s.item.order.vendor_id, f"{d.isocalendar()[0]}W{d.isocalendar()[1]:02d}", s.kind == "STATUS")
        groups.setdefault(key, []).append(s)
    msgs: list[Msg] = []
    for (vid, _wk, _st), stmts in sorted(groups.items(), key=lambda kv: kv[0]):
        v = vendors[vid]
        stmts.sort(key=lambda s: (s.item.tag, s.stage.value))
        for i in range(0, len(stmts), 4):
            chunk = stmts[i:i + 4]
            day = max((s.promise.stated_at if s.promise else s.date) for s in chunk)
            if any(s.kind == "STATUS" for s in chunk):
                day = max(day, max(s.date for s in chunk if s.kind == "STATUS"))
            r = rng.random()
            kind = "CALL_TRANSCRIPT" if (len(chunk) <= 2 and r < 0.3) else ("VENDOR_LETTER" if r < 0.5
                                                                             else "EMAIL")
            if kind == "EMAIL" and rng.random() < 0.3:
                chunk.append(Stmt(kind="CHATTER", item=chunk[0].item))
            msgs.append(Msg(vendor=v, day=day, kind=kind, stmts=chunk,
                            role="logistics" if any(s.stage == Stage.ON_SITE for s in chunk) and rng.random() < 0.4
                            else "sales"))
    extra: list[Msg] = []
    tcount = 0
    for m in msgs:
        for s in list(m.stmts):
            if s.kind != "PROMISE":
                continue
            r = rng.random()
            if r < 0.07:
                s.kind = "CONDITIONAL"
                s.flags.append("CONDITIONAL")
            elif r < 0.12 and m.kind == "EMAIL" and len(m.stmts) == 1:
                # threaded reply: PM asks by tag, vendor answers "the unit"
                tcount += 1
                tid = f"thr_{tcount:03d}"
                q = Stmt(kind="QUESTION", item=s.item, stage=s.stage, ref_style="tag")
                ask_day = max(window[0], m.day - timedelta(days=int(rng.integers(1, 4))))
                extra.append(Msg(vendor=m.vendor, day=ask_day, kind="EMAIL", stmts=[q], role="pm", thread_id=tid,
                                 subject=f"{s.item.tag} schedule"))
                m.thread_id, m.subject = tid, f"Re: {s.item.tag} schedule"
                s.ref_style = "thread"
            elif r < 0.17:
                # conflicting update from the other contact a few days later, more optimistic
                other_day = m.day + timedelta(days=int(rng.integers(1, 6)))
                if other_day > window[1]:
                    continue
                c = Stmt(kind="PROMISE", item=s.item, stage=s.stage, flags=["CONFLICT"],
                         date=s.date - timedelta(days=int(rng.integers(10, 26))),
                         promise=PromiseT(item_id=s.item.tag, vendor_id=m.vendor.vendor_id, stage=s.stage,
                                          stated_at=other_day, promised_date=s.date, actual_date=s.promise.actual_date,
                                          horizon_days=0.0, kind="CONFLICT_ECHO"))
                c.promise.promised_date = c.date
                s.flags.append("CONFLICT")
                extra.append(Msg(vendor=m.vendor, day=other_day, kind="EMAIL", stmts=[c],
                                 role="logistics" if m.role == "sales" else "sales"))
            elif r < 0.20:
                ret_day = max(window[0], m.day - timedelta(days=int(rng.integers(2, 7))))
                extra.append(Msg(vendor=m.vendor, day=ret_day, kind="EMAIL",
                                 stmts=[Stmt(kind="RETRACTION", item=s.item, stage=s.stage, flags=["RETRACTION"])]))
    msgs.extend(extra)
    # chatter-only documents (no commitments)
    vlist = sorted({m.vendor.vendor_id for m in msgs}) or sorted(vendors)
    span = max((window[1] - window[0]).days, 1)
    for _ in range(n_chatter_docs):
        v = vendors[vlist[int(rng.integers(len(vlist)))]]
        its = [it for it in items if it.order.vendor_id == v.vendor_id] or list(items)
        day = window[0] + timedelta(days=int(rng.integers(0, span + 1)))
        msgs.append(Msg(vendor=v, day=day, kind="EMAIL",
                        stmts=[Stmt(kind="CHATTER", item=its[int(rng.integers(len(its)))])
                               for _ in range(int(rng.integers(1, 3)))]))
    for m in msgs:
        m.future = m.day > as_of
    msgs.sort(key=lambda m: (m.day, m.vendor.vendor_id, m.kind, m.thread_id or ""))
    return msgs
