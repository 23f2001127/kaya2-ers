"""Read models for the dashboard (T6.1): shape state + specialist outputs into page-ready Envelopes.

Every response is an Envelope (result, confidence, needs_human, provenance, warnings) so the UI can put a source
popover on every number. Expensive derived views (beliefs, Gantt bands, the independent-mode comparison, the
award) are cached per stored run id: a run id is a hash of every input, so a cached view can never be stale.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from datetime import date
from typing import Any

import numpy as np
from scipy import stats

from ers.common import provenance as prov
from ers.common.confidence import make_confidence
from ers.common.envelope import make_envelope
from ers.pipeline import project as PRJ
from ers.pipeline import run as RUN
from ers.pipeline import state as ST
from ers.schema import Envelope, PipelineResult, Provenance, ReviewTask
from ers.state.repo import Repo

WRITE_LOCK = threading.RLock()         # one pipeline run / approval / ingest at a time
_CACHE: dict[tuple, Any] = {}
_CACHE_LOCK = threading.Lock()


def _cached(key: tuple, fn: Callable[[], Any]) -> Any:
    with _CACHE_LOCK:
        if key in _CACHE:
            return _CACHE[key]
    val = fn()
    with _CACHE_LOCK:
        if len(_CACHE) > 256:
            _CACHE.clear()
        _CACHE[key] = val
    return val


def env(tool: str, as_of: date, result: Any, note: str, provs: list[Provenance] | None = None, conf: float = 1.0,
        reasons: list[str] | None = None, warnings: list[str] | None = None) -> dict:
    e = make_envelope("suite", tool, as_of, result, make_confidence({"c": conf}, note),
                      (provs or []) + [prov.input_ref("state", note=note)], 0.0, extra_human_reasons=reasons or [],
                      warnings=warnings or [])
    return e.model_dump(mode="json")


def dump(e: Envelope) -> dict:
    return e.model_dump(mode="json")


class ProjectAPI:
    """All dashboard reads and writes for projects in one state store."""

    def __init__(self, repo: Repo | None = None, profile: str = "fast") -> None:
        self.repo = repo or PRJ.open_repo()
        self.profile = profile

    # ------------------------------------------------------------------ basics
    def cfg(self) -> RUN.PipelineConfig:
        return PRJ.config(self.profile)

    def state(self, pid: str) -> ST.ProjectState:
        PRJ.ensure(self.repo, pid)
        return ST.load(self.repo, pid)

    def run(self, pid: str) -> PipelineResult:
        PRJ.ensure(self.repo, pid)
        r = PRJ.latest(self.repo, pid)
        if r is None:
            with WRITE_LOCK:
                r = PRJ.latest(self.repo, pid) or RUN.run_pipeline(pid, repo=self.repo, config=self.cfg()).result
        return r

    def inputs(self, pid: str) -> RUN.ProjectInputs:
        r = self.run(pid)
        return _cached((pid, r.run_id, "inputs"), lambda: RUN.project_inputs(self.repo, pid, self.cfg()))

    # ------------------------------------------------------------------ projects
    def projects(self) -> dict:
        ids = set(PRJ.available_worlds()) | {r["project_id"] for r in self.repo.query(
            "SELECT DISTINCT project_id FROM entities WHERE kind='meta'")}
        out = []
        for pid in sorted(ids):
            meta = self.repo.get("meta", pid, "meta")
            row: dict[str, Any] = {"project_id": pid, "initialized": meta is not None}
            if meta:
                p = self.repo.get("projects", pid, pid)
                r = PRJ.latest(self.repo, pid)
                row.update(name=p.get("name"), as_of=meta["as_of"], target=p.get("target_energization"),
                           p_on_time=r.risk.p_on_time if r else None,
                           expected_delay_cost=r.risk.expected_delay_cost if r else None,
                           last_run_id=r.run_id if r else None)
            out.append(row)
        return env("list_projects", date.today(), out, f"{len(out)} project(s)")

    def status(self, pid: str) -> dict:
        from ers.schema import StatusSummary
        from ers.specialists.planner import approvals as AP
        st = self.state(pid)
        r = PRJ.latest(self.repo, pid)
        current = {c.approval_id for c in (r.plan.chosen if r and r.plan else []) if c.approval_id}
        pending = [x for x in self.repo.list(AP.PENDING_KIND, pid) if x.get("status") == "PENDING_APPROVAL"
                   and x["approval_id"] in current]                  # the current plan's approvals only
        s = StatusSummary(project_id=pid, as_of=st.project.as_of, last_run_id=r.run_id if r else None,
                          p_on_time=r.risk.p_on_time if r else None,
                          expected_delay_cost=r.risk.expected_delay_cost if r else None,
                          open_review_tasks=sum(t.status == "OPEN" for t in st.review_tasks),
                          pending_approvals=len(pending), committed_actions=[a.action_id for a in st.committed],
                          processed_events=self.repo.processed_count(pid, "replay:"))
        extra = {"project": st.project.model_dump(mode="json"), "n_items": len(st.items),
                 "n_documents": len(st.documents), "n_events": len(st.events)}
        return env("get_project_status", st.project.as_of, {**s.model_dump(mode="json"), **extra}, "state summary")

    # ------------------------------------------------------------------ risk
    def _snapshot(self, pid: str, r: PipelineResult) -> dict:
        snap = self.repo.get("snapshots", pid, r.run_id)
        if snap is None:                       # runs stored before snapshots existed
            from ers.specialists.simulator import service as S4
            inp = self.inputs(pid)
            snap = _cached((pid, r.run_id, "dist"), lambda: S4.energization_distribution(
                inp.state.project, inp.beliefs, inp.state.activities, inp.sim, committed=inp.state.committed))
        return snap

    def risk(self, pid: str, mode: str = "copula", as_of: str | None = None) -> dict:
        if mode not in ("copula", "independent"):
            raise ValueError("mode must be copula or independent")
        if as_of:
            hits = [x for x in PRJ.runs_in_order(self.repo, pid) if x["run"]["as_of"] == as_of]
            if not hits:
                raise KeyError(f"no stored run as of {as_of}")
            r = PipelineResult.model_validate(hits[-1]["run"])
            if mode != r.risk.correlation_mode:
                raise ValueError("historical runs are stored in copula mode only")
            return self._risk_env(pid, r, r.risk.model_dump(mode="json"), hits[-1]["snapshot"], mode)
        r = self.run(pid)
        if mode == r.risk.correlation_mode:
            return self._risk_env(pid, r, r.risk.model_dump(mode="json"), self._snapshot(pid, r), mode)
        from ers.specialists.simulator import service as S4

        def compute():
            inp = self.inputs(pid)
            sim = {**inp.sim, "correlation_mode": mode, "shapley": False}
            st = inp.state
            e = S4.simulate_energization(st.project, inp.beliefs, st.activities, sim, items=st.items,
                                         committed=st.committed)
            d = S4.energization_distribution(st.project, inp.beliefs, st.activities, sim, committed=st.committed)
            return e.result.model_dump(mode="json"), d
        risk, dist = _cached((pid, r.run_id, "risk", mode), compute)
        return self._risk_env(pid, r, risk, dist, mode, warnings=[
            "independent mode ignores shared factory, commodity and logistics shocks; shown for comparison only",
            "Shapley attribution is computed in copula mode only"])

    def _risk_env(self, pid, r: PipelineResult, risk: dict, dist: dict | None, mode: str, warnings=None) -> dict:
        provs = [prov.model("ers-simulator", "1.0", risk.get("seed"), note=(
            f"N={risk['n_scenarios']} scenarios, {mode}; run {r.run_id} as of {r.as_of}"))]
        el = float(risk.get("expected_delay_cost", 0.0))
        mcse = float((risk.get("mc_standard_errors") or {}).get("expected_delay_cost", 0.0))
        c_mc = 1.0 - min(1.0, mcse / (0.05 * el + 1.0))       # same measure the simulator reports (c_mc)
        e = make_envelope("suite", "energization_risk", r.as_of, {"run_id": r.run_id, "as_of": r.as_of.isoformat(),
                                                                  "mode": mode, "risk": risk, "distribution": dist},
                          make_confidence({"c_mc": c_mc}, "c_mc = 1 − min(1, MCSE(E[L]) / (0.05·E[L] + 1)): "
                                          "Monte Carlo precision of the expected delay cost"),
                          provs + [prov.input_ref("state", note=f"run {r.run_id}")], 0.0,
                          warnings=warnings or r.warnings[:10])
        return e.model_dump(mode="json")

    def timeline(self, pid: str) -> dict:
        PRJ.ensure(self.repo, pid)
        by_day: dict[str, dict] = {}
        for x in PRJ.runs_in_order(self.repo, pid):
            run = x["run"]
            risk = run["risk"]
            by_day[run["as_of"]] = {
                "as_of": run["as_of"], "run_id": run["run_id"], "p_on_time": risk["p_on_time"],
                "quantile_dates": risk["quantile_dates"], "expected_delay_cost": risk["expected_delay_cost"],
                "cvar90_delay_cost": risk["cvar90_delay_cost"], "n_open_review_tasks": len(run["review_tasks"]),
                "top_items": [i["item_id"] for i in risk["item_risk"][:3]],
                "bins": (x["snapshot"] or {}).get("bins")}
        pts = sorted(by_day.values(), key=lambda p: p["as_of"])
        st = ST.load(self.repo, pid)
        for p in pts:
            p["n_events"] = sum(e.stated_at.isoformat() <= p["as_of"] for e in st.events)
        return env("timeline", st.project.as_of, pts, f"{len(pts)} simulated day(s) with a stored run",
                   [prov.model("ers-pipeline", "1.0", note="one stored run per simulated day (replay)")])

    # ------------------------------------------------------------------ items
    def items(self, pid: str) -> dict:
        st = self.state(pid)
        r = self.run(pid)
        risk = {x.item_id: x for x in r.risk.item_risk}
        vend = {v.vendor_id: v.display_name for v in st.vendors}
        out = []
        for it in st.items:
            x = risk.get(it.item_id)
            out.append({"item_id": it.item_id, "category": it.category.value, "vendor_id": it.vendor_id,
                        "vendor_name": vend.get(it.vendor_id), "roj_date": it.roj_date.isoformat(),
                        "description": it.description,
                        "risk": x.model_dump(mode="json") if x else None})
        out.sort(key=lambda o: -(o["risk"] or {}).get("shapley_cost", 0.0))
        return env("list_items", st.project.as_of, out, f"run {r.run_id}")

    def item(self, pid: str, item_id: str) -> dict:
        from ers.specialists.forecaster import service as S2
        from ers.specialists.simulator import service as S4
        inp = self.inputs(pid)
        st = inp.state
        it = next((i for i in st.items if i.item_id == item_id), None)
        if it is None:
            raise KeyError(f"unknown item {item_id}")
        r = self.run(pid)
        belief = next((b for b in inp.beliefs if b.item_id == item_id), None)
        bands = _cached((pid, r.run_id, "bands"), lambda: S4.stage_finish_bands(
            st.project, inp.beliefs, st.activities, inp.sim, committed=st.committed))
        events = sorted((e for e in st.events if e.item_id == item_id), key=lambda e: (e.stated_at, e.event_id))
        docs = {d.doc_id: d for d in st.documents}
        drivers = None
        try:
            drivers = dump(S2.explain_forecast(it, inp.forecaster, st.project.as_of))
        except Exception as exc:  # an out-of-scope item must not break the page
            drivers = {"error": str(exc)}
        risk = next((x for x in r.risk.item_risk if x.item_id == item_id), None)
        vendor = next((v for v in st.vendors if v.vendor_id == it.vendor_id), None)
        out = {
            "item": it.model_dump(mode="json"), "vendor": vendor.model_dump(mode="json") if vendor else None,
            "risk": risk.model_dump(mode="json") if risk else None,
            "belief": belief.model_dump(mode="json") if belief else None, "stage_bands": bands.get(item_id, {}),
            "promises": [{**e.model_dump(mode="json"), "doc_subject": docs[e.doc_id].subject if e.doc_id in docs
                          else None, "doc_sender": docs[e.doc_id].sender if e.doc_id in docs else None}
                         for e in events],
            "drivers": drivers,
            "chases": [c.model_dump(mode="json") for c in r.chases if c.item_id == item_id],
            "actions": [a.model_dump(mode="json") for a in st.catalog if a.item_id == item_id]}
        provs = list(belief.provenance[:8]) if belief else []
        return env("item_detail", st.project.as_of, out, f"run {r.run_id}", provs,
                   conf=belief.confidence if belief else 1.0)

    # ------------------------------------------------------------------ vendors
    def vendors(self, pid: str) -> dict:
        from ers.specialists.reliability import service as S3
        inp = self.inputs(pid)
        st = inp.state
        r = self.run(pid)
        phi = {x.item_id: x.shapley_cost for x in r.risk.item_risk}
        out = []
        for v in st.vendors:
            items = [i.item_id for i in st.items if i.vendor_id == v.vendor_id]
            e = S3.score_vendor(v.vendor_id, inp.reliability, as_of=st.project.as_of, repo=self.repo,
                                project_id=pid)
            rel = e.result
            out.append({"vendor": v.model_dump(mode="json"), "reliability": rel.model_dump(mode="json"),
                        "provenance": [p.model_dump(mode="json") for p in e.provenance],
                        "confidence": e.confidence.score, "needs_human": e.needs_human,
                        "items": items, "exposure": float(sum(max(phi.get(i, 0.0), 0.0) for i in items)),
                        "density": bias_density(rel.bias_mean, rel.bias_sd, rel.posterior.get("a"))})
        out.sort(key=lambda o: -o["exposure"])
        return env("vendor_reports", st.project.as_of, out, f"{len(out)} vendors · run {r.run_id}")

    # ------------------------------------------------------------------ plan, approvals, chases
    def plan(self, pid: str) -> dict:
        from ers.specialists.planner import approvals as AP
        st = self.state(pid)
        r = self.run(pid)
        cat = {a.action_id: a for a in st.catalog}
        pend = {x["approval_id"]: x for x in self.repo.list(AP.PENDING_KIND, pid)}
        plan = r.plan.model_dump(mode="json") if r.plan else None
        if plan:
            for c in plan["chosen"]:
                a = cat.get(c["action_id"])
                c["description"] = a.description if a else None
                c["approval_status"] = (pend.get(c["approval_id"]) or {}).get("status") if c["approval_id"] else None
        committed = [{"action": a.model_dump(mode="json")} for a in st.committed]
        decided = self.repo.approvals(pid)
        out = {"run_id": r.run_id, "plan": plan, "committed": committed, "decisions": decided,
               "catalog_size": len(st.catalog)}
        provs = [p for c in (r.plan.chosen if r.plan else []) for p in c.provenance][:12]
        reasons = ["recovery actions await approval"] if plan and any(
            c.get("approval_status") == "PENDING_APPROVAL" for c in plan["chosen"]) else []
        return env("recovery_plan", r.as_of, out, f"run {r.run_id}", provs, reasons=reasons)

    def approve(self, approval_id: str, approver: str, decision: str, idempotency_key: str,
                project_id: str | None = None, rerun: bool = True) -> dict:
        from ers.specialists.planner import service as S5
        pid = project_id or self._find("recommendations", approval_id)
        with WRITE_LOCK:
            st = self.state(pid)
            a = S5.approve_action(approval_id, approver, decision, idempotency_key, repo=self.repo, project_id=pid,
                                  as_of=st.project.as_of)
            run = None
            if rerun and not a.result.replayed:
                re = RUN.run_pipeline(pid, repo=self.repo, config=self.cfg())
                run = {"run_id": re.result.run_id, "p_on_time": re.result.risk.p_on_time,
                       "expected_delay_cost": re.result.risk.expected_delay_cost}
        out = dump(a)
        out["result"] = {**out["result"], "project_id": pid, "rerun": run}
        return out

    def chases(self, pid: str, min_evoi: float = 1000.0) -> dict:
        """Calls worth making (EVOI ≥ min_evoi) and items that look late but where no answer changes the plan."""
        r = self.run(pid)
        worth = [c for c in r.chases if c.evoi >= min_evoi]
        zero = [c for c in r.chases if c.evoi < min_evoi]
        listed = {c.item_id for c in worth}
        risk = {x.item_id: x for x in r.risk.item_risk}
        not_worth = []
        for c in zero:
            x = risk.get(c.item_id)
            not_worth.append({"item_id": c.item_id, "vendor_id": c.vendor_id, "evoi": c.evoi,
                              "p_late_vs_roj": x.p_late_vs_roj if x else None,
                              "criticality": x.criticality_index if x else None,
                              "shapley_cost": x.shapley_cost if x else None, "why": c.why})
        seen = listed | {c.item_id for c in zero}
        for x in sorted((x for x in r.risk.item_risk if x.item_id not in seen and x.p_late_vs_roj >= 0.3),
                        key=lambda x: -x.p_late_vs_roj)[:6]:
            not_worth.append({"item_id": x.item_id, "vendor_id": None, "evoi": None, "p_late_vs_roj": x.p_late_vs_roj,
                              "criticality": x.criticality_index, "shapley_cost": x.shapley_cost,
                              "why": (f"likely late vs its required-on-job date ({x.p_late_vs_roj:.0%}) but on the "
                                      f"critical path in only {x.criticality_index:.0%} of scenarios, so an answer "
                                      "would not change what we do")})
        provs = [p for c in worth for p in c.provenance][:10]
        return env("chase_list", r.as_of, {"run_id": r.run_id, "calls": [c.model_dump(mode="json") for c in worth],
                                          "late_not_worth_calling": not_worth,
                                          "min_evoi": min_evoi}, f"run {r.run_id}", provs)

    def award(self, pid: str, risk_aversion: float = 0.0) -> dict:
        from ers.common.io import read_json
        from ers.schema import Bid
        from ers.specialists.award import service as S6
        r = self.run(pid)
        lam = round(float(risk_aversion), 3)

        def compute():
            inp = self.inputs(pid)
            st = inp.state
            path = st.world / "catalog" / "bids.json"
            if not path.exists():
                raise KeyError("this project has no open package with bids")
            pkg = read_json(path)
            bids = [Bid.model_validate(b) for b in pkg["bids"]]
            e = S6.risk_adjusted_award(pkg, bids, st.project, inp.beliefs, st.activities, lam, items=st.items,
                                       forecaster=inp.forecaster, reliability=inp.reliability,
                                       n_scenarios=self.cfg().n_scenarios, seed=self.cfg().seed)
            out = dump(e)
            out["result"]["package"] = {k: v for k, v in pkg.items() if k != "bids"}
            out["result"]["bids"] = pkg["bids"]
            return out
        return _cached((pid, r.run_id, "award", lam), compute)

    # ------------------------------------------------------------------ review, audit, documents
    def review_tasks(self, pid: str, status: str = "OPEN") -> dict:
        st = self.state(pid)
        items = {i.item_id: i for i in st.items}
        out = []
        for t in sorted(st.review_tasks, key=lambda t: (t.created_at, t.task_id), reverse=True):
            if status != "ALL" and t.status != status:
                continue
            row = t.model_dump(mode="json")
            ev = next((self.repo.get("promise_events", pid, ref) for ref in t.refs
                       if ref.startswith("ev") and self.repo.get("promise_events", pid, ref)), None)
            if ev is None:
                ev = next((self.repo.get("promise_events", pid, ref) for ref in t.refs
                           if self.repo.get("promise_events", pid, ref)), None)
            row["event"] = ev
            row["doc_id"] = next((ref for ref in t.refs if self.repo.get("documents", pid, ref)), None)
            if ev and t.kind == "AMBIGUOUS_LINK":
                row["candidates"] = [{"item_id": c, "score": s, "vendor_id": items[c].vendor_id if c in items
                                      else None} for c, s in ev["link"]["candidates"][:5]]
            row["resolution"] = self.repo.get("review_resolutions", pid, t.task_id)
            out.append(row)
        return env("review_tasks", st.project.as_of, out, f"{len(out)} task(s)")

    def resolve(self, task_id: str, resolution: str, resolver: str, dismiss: bool = False,
                item_id: str | None = None, project_id: str | None = None) -> dict:
        pid = project_id or self._find("review_tasks", task_id)
        with WRITE_LOCK:
            t = PRJ.resolve_review_task(self.repo, pid, task_id, resolution, resolver, dismiss, item_id)
        return env("resolve_review_task", self.state(pid).project.as_of, t.model_dump(mode="json"),
                   f"resolved by {resolver}", [prov.human(task_id, note=f"{resolver}: {resolution}")])

    def audit(self, pid: str, limit: int = 200) -> dict:
        st = self.state(pid)
        rows = self.repo.audit_rows(limit)
        decisions = self.repo.approvals(pid)
        res = self.repo.list("review_resolutions", pid)
        return env("audit_log", st.project.as_of, {"tool_calls": rows, "approvals": decisions,
                                                  "review_resolutions": res},
                   f"{len(rows)} tool call(s) (all projects in this store), {len(decisions)} decision(s)")

    def document(self, doc_id: str, project_id: str | None = None) -> dict:
        pid = project_id or self._find("documents", doc_id)
        raw = self.repo.get("documents", pid, doc_id)
        if raw is None:
            raise KeyError(f"unknown document {doc_id}")
        evs = [e for e in self.repo.list("promise_events", pid) if e["doc_id"] == doc_id]
        hl = [{"start": e["quote_span"][0], "end": e["quote_span"][1], "event_id": e["event_id"],
               "item_id": e["item_id"], "stage": e["stage"], "promised_date": e["promised_date"],
               "event_type": e["event_type"], "flags": e["flags"]} for e in evs]
        doc = {k: v for k, v in raw.items() if not k.startswith("_")}
        return env("document", self.state(pid).project.as_of, {"project_id": pid, "document": doc,
                                                              "status": raw.get("_status"),
                                                              "highlights": sorted(hl, key=lambda h: h["start"])},
                   f"document {doc_id}", [prov.doc(doc_id, note=raw.get("source_path"))])

    # ------------------------------------------------------------------ writes
    def run_now(self, pid: str, profile: str | None = None) -> dict:
        PRJ.ensure(self.repo, pid)
        with WRITE_LOCK:
            return dump(RUN.run_pipeline(pid, repo=self.repo, config=PRJ.config(profile or self.profile)))

    def ingest(self, pid: str, text: str, sender: str | None = None, subject: str | None = None,
               kind: str = "EMAIL") -> dict:
        with WRITE_LOCK:
            return dump(PRJ.ingest_document(self.repo, pid, text, sender=sender, subject=subject, kind=kind,
                                            profile=self.profile))

    def what_if(self, pid: str, overrides: dict[str, float]) -> dict:
        from ers.specialists.simulator import service as S4
        inp = self.inputs(pid)
        st = inp.state
        return dump(S4.what_if(st.project, inp.beliefs, st.activities, overrides, {**inp.sim, "shapley": False},
                               items=st.items, committed=st.committed))

    def _find(self, kind: str, entity_id: str) -> str:
        row = self.repo.query_one("SELECT project_id FROM entities WHERE kind=? AND entity_id=? LIMIT 1",
                                  (kind, entity_id))
        if row is None:
            raise KeyError(f"unknown {kind[:-1]} {entity_id}")
        return row["project_id"]


def bias_density(mean: float, sd: float, a: float | None, n: int = 61) -> list[dict]:
    """Posterior density of a vendor's log-bias: Student-t with 2a degrees of freedom (NIG marginal), scaled to
    the reported posterior SD; a normal when `a` is unknown."""
    sd = max(float(sd), 1e-4)
    df = 2.0 * float(a) if a else None
    if df and df > 2:
        scale = sd * np.sqrt((df - 2) / df)
        dist = stats.t(df, loc=mean, scale=scale)
    else:
        dist = stats.norm(loc=mean, scale=sd)
    lo, hi = dist.ppf(0.005), dist.ppf(0.995)
    xs = np.linspace(lo, hi, n)
    return [{"x": float(x), "density": float(y)} for x, y in zip(xs, dist.pdf(xs), strict=True)]


__all__ = ["ProjectAPI", "ReviewTask", "bias_density"]
