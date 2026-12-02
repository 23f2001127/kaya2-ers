"""Specialist MCP tools (T5.2, T5.4). Every tool accepts inline objects; training history is a path
(`history_ref`: a generated world folder, its `history/` folder, or a compatible CSV) defaulting to the demo world.
Descriptions are written for an agent reader: when to use the tool, what goes in, what comes out."""

from datetime import date
from typing import Any

from mcp.server.mcpserver import MCPServer

from ers.mcp_servers.base import envelope_tool, resolve_history
from ers.schema import (
    Action,
    Activity,
    Bid,
    DateDistribution,
    Document,
    DurationDistribution,
    Item,
    ItemBelief,
    Project,
    PromiseEvent,
    Stage,
    Vendor,
)


# ------------------------------------------------------------------------------------------------ S1 extractor
def register_extractor(server: MCPServer) -> None:
    from ers.specialists.extractor import service as S1
    from ers.specialists.extractor.local import get_llm
    from ers.specialists.extractor.registry import Registry

    @envelope_tool("extractor")
    def extract_promises(documents: list[Document], items: list[Item], vendors: list[Vendor],
                         thread_context: list[PromiseEvent] | None = None, backend: str | None = None):
        """Use when vendor emails, call transcripts or letters arrive and you need the dated commitments in them.
        Inputs: the documents (full text + received_at), the project's items and vendors (to link references),
        optional earlier events of the same thread. Returns verified PromiseEvents (each quote is checked to be an
        exact substring of its document), review tasks for ambiguous links/dates/conflicts, and rejected
        extractions. Backend: local model or rules by default (no paid API)."""
        return S1.extract_promises(documents, Registry(items, vendors), thread_context, llm=get_llm(backend))

    @envelope_tool("extractor")
    def link_reference(text: str, items: list[Item], vendors: list[Vendor], sender: str | None = None):
        """Use to find which item a phrase refers to ("line 2 of PO-40171", "the 2500 kVA unit for Hall-B").
        Returns ranked candidates with scores, the linking methods used and a margin-based link confidence;
        needs_human when the reference is ambiguous."""
        return S1.link_reference(text, Registry(items, vendors), sender)

    server.add_tool(extract_promises)
    server.add_tool(link_reference)


# ------------------------------------------------------------------------------------------------ S2 forecaster
def register_forecaster(server: MCPServer) -> None:
    from ers.specialists.forecaster import service as S2

    @envelope_tool("forecaster")
    def fit_forecaster(history_ref: str | None = None):
        """Use to (re)train the lead-time model on a history of completed orders and check its calibration.
        Returns held-out coverage of the 50/80/90% intervals per stage and for the whole order-to-site chain."""
        return S2.fit_forecaster(resolve_history(history_ref))

    @envelope_tool("forecaster")
    def forecast_lead_time(item: Item, as_of: date, history_ref: str | None = None,
                           stage_status: dict[str, float] | None = None, vendor_id: str | None = None):
        """Use for the OUTSIDE VIEW of how long an item's remaining procurement stages will take (reference class
        of similar past orders). Returns a calibrated duration distribution (quantiles p05..p95) per remaining
        stage, the drivers, and data sufficiency. In-progress stages are truncated (remaining time only).
        needs_human for unseen categories or features outside the training range."""
        return S2.forecast_lead_time(item, as_of, resolve_history(history_ref), stage_status, vendor_id)

    @envelope_tool("forecaster")
    def order_by_date(item: Item, roj_date: date, confidence_level: float = 0.9, as_of: date | None = None,
                      history_ref: str | None = None):
        """Use when an item is not yet ordered: the latest order date that still arrives by the required-on-site
        date with the given probability (e.g. 0.9). Returns the date and the order-to-site chain distribution."""
        return S2.order_by_date(item, roj_date, resolve_history(history_ref), confidence_level, as_of=as_of)

    @envelope_tool("forecaster")
    def explain_forecast(item: Item, as_of: date | None = None, history_ref: str | None = None):
        """Use to say WHAT DRIVES an item's lead time: category baseline (with its public benchmark source) and
        multiplicative effects (custom design, voltage, rating, market tightness, region, manufacturer)."""
        return S2.explain_forecast(item, resolve_history(history_ref), as_of)

    for f in (fit_forecaster, forecast_lead_time, order_by_date, explain_forecast):
        server.add_tool(f)


# ------------------------------------------------------------------------------------------------ S3 reliability
def register_reliability(server: MCPServer) -> None:
    from ers.specialists.reliability import service as S3

    @envelope_tool("reliability")
    def score_vendor(vendor_id: str, history_ref: str | None = None, as_of: date | None = None):
        """Use to answer "is this vendor safe to trust with a critical date?". Returns the vendor's optimism bias
        (fraction of the horizon its promises run late, with 90% CI), Promise Integrity Score, label (RELIABLE /
        OPTIMISTIC / PADDED / UNCERTAIN / INSUFFICIENT_DATA), revision momentum and a plain-English summary."""
        return S3.score_vendor(vendor_id, resolve_history(history_ref), as_of=as_of)

    @envelope_tool("reliability")
    def adjust_promise(promise_event: PromiseEvent, as_of: date, history_ref: str | None = None):
        """Use to turn a vendor's promised date into a realistic date distribution (INSIDE VIEW), corrected for
        that vendor's track record. Returns a DateDistribution anchored at as_of."""
        return S3.adjust_promise(promise_event, resolve_history(history_ref), as_of=as_of)

    @envelope_tool("reliability")
    def fuse_belief(promise_dist: DateDistribution, reference_dist: DurationDistribution,
                    stage: Stage = Stage.ON_SITE):
        """Use to combine the inside view (adjusted promise) with the outside view (forecast) for one milestone.
        Returns the fused distribution and a disagreement z-score; z > 2 is flagged, z > 3 needs a human."""
        return S3.fuse_belief(promise_dist, reference_dist, stage=stage)

    @envelope_tool("reliability")
    def update_with_actual(vendor_id: str, promise_event_id: str, actual_date: date, promise_event: PromiseEvent,
                           item_promise_count: int = 1, history_ref: str | None = None,
                           project_id: str = "default"):
        """Use when a promised milestone actually happens: updates the vendor's reliability posterior online.
        Idempotent on promise_event_id (repeating it changes nothing)."""
        from ers.common.config import get_settings
        from ers.state.repo import Repo
        return S3.update_with_actual(vendor_id, promise_event_id, actual_date, promise=promise_event,
                                     history=resolve_history(history_ref), item_promise_count=item_promise_count,
                                     repo=Repo(get_settings().db_path), project_id=project_id)

    for f in (score_vendor, adjust_promise, fuse_belief, update_with_actual):
        server.add_tool(f)


# ------------------------------------------------------------------------------------------------ S4 simulator
def register_simulator(server: MCPServer) -> None:
    from ers.specialists.simulator import service as S4

    @envelope_tool("simulator")
    def simulate_energization(project: Project, beliefs: list[ItemBelief], activities: list[Activity],
                              settings: dict[str, Any] | None = None, items: list[Item] | None = None):
        """Use for the probability of energizing by the target date. Monte Carlo over all item beliefs and the
        schedule graph with correlated shocks. Returns P(on time), P10/P50/P80/P90 dates, expected and tail (CVaR90)
        delay cost, and per-item risk ownership (Shapley $), criticality and cruciality. settings: n_scenarios,
        seed, correlation_mode (copula|independent), shapley (bool)."""
        return S4.simulate_energization(project, beliefs, activities, settings, items=items)

    @envelope_tool("simulator")
    def attribute_risk(project: Project, beliefs: list[ItemBelief], activities: list[Activity],
                       settings: dict[str, Any] | None = None, items: list[Item] | None = None):
        """Use to say WHO OWNS the delay risk: each item's Shapley share of expected delay cost in dollars (shares
        add up to the total), with 95% CIs, next to its criticality index."""
        return S4.attribute_risk(project, beliefs, activities, settings, items=items)

    @envelope_tool("simulator")
    def compare_correlation(project: Project, beliefs: list[ItemBelief], activities: list[Activity],
                            settings: dict[str, Any] | None = None, items: list[Item] | None = None):
        """Use to show how much shared shocks (same factory, commodity, shipping lane) widen the risk: the same
        simulation with and without correlation."""
        return S4.compare_correlation(project, beliefs, activities, settings, items=items)

    @envelope_tool("simulator")
    def what_if(project: Project, beliefs: list[ItemBelief], activities: list[Activity], overrides: dict[str, float],
                settings: dict[str, Any] | None = None, items: list[Item] | None = None):
        """Use for scenario questions like "what if SG-B-02 ships 3 weeks late?": overrides map item_id → days its
        arrival shifts (positive = later). Same scenarios as the base run, so differences are not noise."""
        return S4.what_if(project, beliefs, activities, overrides, settings, items=items)

    for f in (simulate_energization, attribute_risk, compare_correlation, what_if):
        server.add_tool(f)


# ------------------------------------------------------------------------------------------------ S5 planner
def register_planner(server: MCPServer) -> None:
    from ers.specialists.forecaster.fit import fit_history as fit_fc
    from ers.specialists.planner import service as S5
    from ers.specialists.reliability.model import fit_history as fit_rel

    @envelope_tool("planner")
    def recommend_recovery(project: Project, beliefs: list[ItemBelief], activities: list[Activity],
                           catalog: list[Action], budget: float | None = None, items: list[Item] | None = None,
                           committed: list[Action] | None = None, seed: int = 0, history_ref: str | None = None):
        """Use to decide which recovery actions to buy within a budget (expedite, air freight, alternate source,
        resequencing, temporary power). Chooses ONLY among the catalog offers given. Returns the plan with per-action
        cost, days gained, expected delay cost avoided (out of sample, with CI), the runner-up and a templated
        rationale citing each offer's source. Spending actions are PENDING_APPROVAL: a person must approve."""
        h = resolve_history(history_ref)
        return S5.recommend_recovery(project, beliefs, activities, catalog, budget, items=items,
                                     committed=committed or [], seed=seed, forecaster=fit_fc(h, persist=False),
                                     reliability=fit_rel(h))

    @envelope_tool("planner")
    def plan_chases(project: Project, beliefs: list[ItemBelief], activities: list[Activity], catalog: list[Action],
                    call_budget: int | None = None, items: list[Item] | None = None, seed: int = 0,
                    history_ref: str | None = None):
        """Use for "who should I call today?": ranks vendor calls by expected value of information, i.e. how much
        the answer could change a decision. Late items whose answer cannot change anything score ≈ $0."""
        h = resolve_history(history_ref)
        return S5.plan_chases(project, beliefs, activities, catalog, call_budget, items=items, seed=seed,
                              reliability=fit_rel(h), forecaster=fit_fc(h, persist=False))

    @envelope_tool("planner")
    def evaluate_plan(project: Project, beliefs: list[ItemBelief], activities: list[Activity], action_ids: list[str],
                      catalog: list[Action], items: list[Item] | None = None, seed: int = 0,
                      history_ref: str | None = None):
        """Use to see the energization risk if a given set of catalog actions were taken (no approval implied)."""
        h = resolve_history(history_ref)
        return S5.evaluate_plan(project, beliefs, activities, action_ids, catalog, items=items, seed=seed,
                                forecaster=fit_fc(h, persist=False), reliability=fit_rel(h))

    for f in (recommend_recovery, plan_chases, evaluate_plan):
        server.add_tool(f)


# ------------------------------------------------------------------------------------------------ S6 award
def register_award(server: MCPServer) -> None:
    from ers.specialists.award import service as S6
    from ers.specialists.forecaster.fit import fit_history as fit_fc
    from ers.specialists.reliability.model import fit_history as fit_rel

    @envelope_tool("award")
    def risk_adjusted_award(package: dict[str, Any], bids: list[Bid], project: Project, beliefs: list[ItemBelief],
                            activities: list[Activity], items: list[Item], risk_aversion: float = 0.0, seed: int = 0,
                            history_ref: str | None = None):
        """Use to compare bids for a package by TOTAL risk-adjusted cost (price + expected delay cost + risk
        aversion × tail cost), correcting each quoted date for the bidder's track record. package: {package_id,
        items: [item ids], award_date}. Returns the ranking, P(best) and cited reasons; needs_human if P(best) < 0.7
        or a bidder has too little history. Chooses only among the bids given."""
        h = resolve_history(history_ref)
        return S6.risk_adjusted_award(package, bids, project, beliefs, activities, risk_aversion, items=items,
                                      forecaster=fit_fc(h, persist=False), reliability=fit_rel(h), seed=seed)

    server.add_tool(risk_adjusted_award)


SPECIALIST_REGISTRARS = {
    "extractor": register_extractor, "forecaster": register_forecaster, "reliability": register_reliability,
    "simulator": register_simulator, "planner": register_planner, "award": register_award,
}
