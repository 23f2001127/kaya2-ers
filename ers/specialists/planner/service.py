"""S5 Recovery & Chase Planner: service functions (T3.5.7, MD §7.5).

    recommend_recovery(project, beliefs, activities, catalog, budget)  → Envelope[RecoveryPlan]
    plan_chases(project, beliefs, activities, catalog, call_budget)    → Envelope[list[ChaseItem]]
    evaluate_plan(project, beliefs, activities, action_ids, catalog)   → Envelope[EnergizationRisk]
    approve_action(approval_id, approver, decision, idempotency_key)   → Envelope[ApprovalRecord]
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import date

import numpy as np

from ers.audit.log import audited
from ers.common import provenance as prov
from ers.common.confidence import make_confidence
from ers.common.config import get_settings
from ers.common.dates import to_offset
from ers.common.envelope import make_envelope
from ers.common.io import sha256_of
from ers.common.rng import derive_seed
from ers.common.templates import format_money, format_pct
from ers.schema import (
    Action,
    Activity,
    ApprovalRecord,
    ChaseItem,
    EnergizationRisk,
    Envelope,
    Item,
    ItemBelief,
    Project,
    ProposedAction,
    RecoveryPlan,
)
from ers.specialists.planner import approvals as AP
from ers.specialists.planner.effects import DURATION, STRUCTURAL
from ers.specialists.planner.evaluate import PlanEvaluator, mean_ci, paired_win_rate
from ers.specialists.planner.evoi import cost_matrix, evoi, plan_menu
from ers.specialists.planner.greedy import feasible, greedy
from ers.specialists.planner.milp import solve_milp
from ers.specialists.simulator import service as S4
from ers.specialists.simulator.engine import forward, sample_durations
from ers.specialists.simulator.graph import build_graph, item_node_id
from ers.state.repo import Repo

SPECIALIST = "planner"
MODEL_NAME = "ers-planner"
MODEL_VERSION = "1.0"
MAX_VARIANTS = 3
VERB = {"EXPEDITE": "Expedite", "AIR_FREIGHT": "Air-freight", "ALT_SOURCE": "Re-source", "RESEQUENCE": "Resequence",
        "TEMP_POWER": "Temporary power"}


# ----------------------------------------------------------------------------------------------- helpers
def validate_catalog(catalog: Sequence[Action], chosen_ids: Sequence[str] = ()) -> dict[str, Action]:
    """Rule 5: the planner only ever chooses among catalog actions."""
    by_id = {a.action_id: a for a in catalog}
    unknown = [i for i in chosen_ids if i not in by_id]
    if unknown:
        raise ValueError(f"actions not in the input catalog: {unknown}")
    return by_id


def prepare_alt_sources(catalog: Sequence[Action], items: Sequence[Item] | None, as_of: date, forecaster,
                        reliability, seed: int = 0) -> tuple[list[Action], list[str]]:
    """Attach `alt_chain` (the alternative's arrival belief from S3 + S2) to ALT_SOURCE offers."""
    out, notes = [], []
    by_item = {it.item_id: it for it in items or []}
    for a in catalog:
        if a.kind != "ALT_SOURCE" or "alt_chain" in a.effect:
            out.append(a)
            continue
        it = by_item.get(a.item_id or "")
        if it is None or forecaster is None or reliability is None:
            notes.append(f"{a.action_id}: cannot model the alternative without item, forecaster and reliability")
            continue
        from datetime import timedelta

        from ers.pipeline.beliefs import quote_belief
        e = a.effect
        order = as_of + timedelta(days=int(e.get("order_delay_days", 0)))
        sb, _, _, _ = quote_belief(it, e["alt_vendor_id"], as_of, forecaster, reliability, source=a.source,
                                   quoted_lead_time_days=e.get("quoted_lead_time_days"), quoted_at=as_of,
                                   order_date=order, region=e.get("alt_region"), factory_id=e.get("alt_factory_id"),
                                   seed=seed)
        out.append(a.model_copy(update={"effect": {**e, "alt_chain": sb.finish_date.offset.model_dump(mode="json")}}))
    return out, notes


def _evaluator(project: Project, beliefs, activities, n: int, seed: int, s: S4.SimSettings) -> PlanEvaluator:
    g = build_graph(beliefs, activities, project.as_of, item_start=s.item_start, loading_scale=s.loading_scale)
    D = sample_durations(g, n, seed, independent=s.correlation_mode == "independent")
    return PlanEvaluator(g, D, to_offset(project.target_energization, project.as_of), project.delay_cost_per_day,
                         derive_seed(seed, "actions"))


def _arrival_median_gain(ev: PlanEvaluator, with_a: Sequence[Action], without_a: Sequence[Action], a: Action
                         ) -> float:
    """Days gained at the median by `a`: on its item's arrival, or on energization for schedule actions."""
    from ers.specialists.planner.effects import apply_actions

    def node_finish(acts):
        ap = apply_actions(ev.g, ev.D, acts, ev.seed, ev._structural) if acts else None
        g, D = (ap.graph, ap.D) if ap else (ev.g, ev.D)
        F, _ = forward(g, D, track=False)
        if a.item_id and item_node_id(a.item_id, "ON_SITE") in g.index:
            return F[:, g.index[item_node_id(a.item_id, "ON_SITE")]]
        return F[:, g.energization]
    return float(np.median(node_finish(without_a) - node_finish(with_a)))


def _rationale(a: Action, days: float, gain_ci: tuple[float, float], gain: float, p_beats: float, n_oos: int) -> str:
    if a.item_id or not a.description:   # project-level actions (temporary power) carry a full description
        what = f"{VERB.get(a.kind, a.kind)} {a.item_id or a.action_id}"
    else:
        what = a.description
    loc = f", {a.source.locator}" if a.source.locator else ""
    return (f"{what}: costs {format_money(a.cost)}, saves {days:.0f} days at the median, "
            f"cuts expected delay cost by {format_money(gain)} (95% CI {format_money(gain_ci[0])} to "
            f"{format_money(gain_ci[1])}). The plan costs less than the next-best plan in {format_pct(p_beats)} of "
            f"{n_oos:,} fresh scenarios. Source: {a.source.ref}{loc}.")


def planner_cfg(overrides=None):
    """Planner settings, optionally overridden per call (e.g. the replayer's faster profile)."""
    cfg = get_settings().planner
    return cfg.model_copy(update=dict(overrides)) if overrides else cfg


# ----------------------------------------------------------------------------------------------- recovery
def optimize(project: Project, beliefs, activities, candidates: Sequence[Action], budget: float | None,
             committed: Sequence[Action], s: S4.SimSettings, seed: int, overrides=None):
    cfg = planner_cfg(overrides)
    ev_g = _evaluator(project, beliefs, activities, cfg.greedy_scenarios, derive_seed(seed, "greedy"), s)
    gr = greedy(ev_g, candidates, budget, fixed=committed)
    # MILP per structural variant (none + the best standalone structural actions)
    base_val = ev_g.evaluate(list(committed)).expected
    structural = [a for a in candidates if a.kind in STRUCTURAL]
    dur = [a for a in candidates if a.kind in DURATION]
    standalone = []
    for a in structural:
        if feasible(a, list(committed), budget):
            gain = base_val - ev_g.evaluate(list(committed) + [a]).expected
            if gain > 0:
                standalone.append((gain, a))
    variants = [[]] + [[a] for _, a in sorted(standalone, key=lambda x: (-x[0], x[1].action_id))[:MAX_VARIANTS]]
    ev_k = _evaluator(project, beliefs, activities, cfg.milp_scenarios, derive_seed(seed, "milp"), s)
    best = None
    statuses = []
    for v in variants:
        r = solve_milp(ev_k, list(committed) + v, [a for a in dur if not any(
            x.exclusive_group and x.exclusive_group == a.exclusive_group for x in v)], budget, cfg.milp_time_limit_s)
        statuses.append(r.status)
        if r.objective is None:
            continue
        ids = [a.action_id for a in v] + r.action_ids
        if best is None or r.objective < best[0]:
            best = (r.objective, ids, r)
    by_id = {a.action_id: a for a in candidates}
    milp_plan = [by_id[i] for i in best[1]] if best else None
    return gr, milp_plan, best[2] if best else None, statuses, ev_g


@audited(SPECIALIST, "recommend_recovery")
def recommend_recovery(project: Project, beliefs: Sequence[ItemBelief], activities: Sequence[Activity],
                       catalog: Sequence[Action], budget: float | None = None, *, items: Sequence[Item] | None = None,
                       committed: Sequence[Action] = (), settings=None, seed: int = 0, forecaster=None,
                       reliability=None, repo: Repo | None = None, planner_overrides=None
                       ) -> Envelope[RecoveryPlan]:
    cfg = planner_cfg(planner_overrides)
    s = replace(S4.SimSettings.from_any(settings), shapley=False, seed=seed)
    budget = project.recovery_budget if budget is None else budget
    validate_catalog(catalog, [a.action_id for a in committed if a.action_id in {c.action_id for c in catalog}])
    cat, notes = prepare_alt_sources(catalog, items, project.as_of, forecaster, reliability, seed)
    done = {a.action_id for a in committed}
    candidates = [a for a in cat if a.kind != "CHASE" and a.action_id not in done]
    gr, milp_plan, milp_res, statuses, _ = optimize(project, beliefs, activities, candidates, budget, committed, s,
                                                    seed, planner_overrides)
    # out-of-sample comparison on fresh scenarios (avoids the optimizer's curse)
    ev_o = _evaluator(project, beliefs, activities, cfg.oos_scenarios, derive_seed(seed, "oos"), s)
    fixed = list(committed)
    sunk = float(sum(a.cost for a in committed))
    plans = {"greedy": gr.actions}
    if milp_plan is not None:
        plans["milp_saa"] = milp_plan
    evals = {k: ev_o.evaluate(fixed + v) for k, v in plans.items()}
    solver = min(evals, key=lambda k: (evals[k].expected, k != "milp_saa"))
    chosen = plans[solver]
    ce = evals[solver]
    # runner-up: the best genuinely different plan (other solver, do-nothing, drop one, add one action that changes
    # the delay outcome); adding a pure cost is never a real alternative
    key = tuple(sorted(a.action_id for a in chosen))
    alts: dict[tuple[str, ...], list[Action]] = {}
    for v in plans.values():
        alts[tuple(sorted(a.action_id for a in v))] = v
    alts[()] = []
    for a in chosen:
        alts[tuple(sorted(x.action_id for x in chosen if x is not a))] = [x for x in chosen if x is not a]
    base_loss = ce.per_scenario - ce.fixed_cost
    for a in candidates:
        if feasible(a, fixed + chosen, budget):
            e = ev_o.evaluate(fixed + chosen + [a])
            if np.mean(np.abs((e.per_scenario - e.fixed_cost) - base_loss) > 1e-6) >= 0.01:
                alts[tuple(sorted([*key, a.action_id]))] = chosen + [a]
    alts.pop(key, None)
    if alts:
        ru_key = min(alts, key=lambda k: (ev_o.evaluate(fixed + alts[k]).expected, k))
        ru = ev_o.evaluate(fixed + alts[ru_key])
        p_beats = paired_win_rate(ce, ru)
        diff = ru.per_scenario - ce.per_scenario
        se = float(diff.std(ddof=1) / np.sqrt(diff.size)) if diff.size > 1 else 0.0
        from scipy import special
        p_better = float(special.ndtr(diff.mean() / se)) if se > 0 else (1.0 if diff.mean() >= 0 else 0.0)
        runner_up = list(ru_key)
    else:
        p_beats, p_better, runner_up = 1.0, 1.0, []
    before = ev_o.evaluate(fixed)
    # per-action attribution in greedy order on the fresh scenarios
    order = [a for a in gr.actions if a in chosen] + [a for a in chosen if a not in gr.actions]
    plan_key = sha256_of({"p": project.project_id, "as_of": project.as_of.isoformat(), "seed": seed,
                          "beliefs": [b.model_dump(mode="json") for b in beliefs], "chosen": list(key)})[:16]
    proposed, pending = [], {}
    prefix: list[Action] = []
    for a in order:
        e0, e1 = ev_o.evaluate(fixed + prefix), ev_o.evaluate(fixed + prefix + [a])
        loss_cut = e0.expected_loss - e1.expected_loss
        lo, hi = mean_ci((e0.per_scenario - e0.fixed_cost) - (e1.per_scenario - e1.fixed_cost))
        days = _arrival_median_gain(ev_o, fixed + prefix + [a], fixed + prefix, a)
        need = AP.requires_approval(a)
        apr = AP.approval_id(project.project_id, plan_key, a.action_id) if need else None
        if apr:
            pending[apr] = a
        proposed.append(ProposedAction(
            action_id=a.action_id, kind=a.kind, item_id=a.item_id, cost=a.cost,
            status="PENDING_APPROVAL" if need else "PROPOSED", marginal_benefit=loss_cut, days_gained_p50=days,
            requires_approval=need, approval_id=apr,
            rationale=_rationale(a, days, (lo, hi), loss_cut, p_beats, ev_o.n),
            provenance=[a.source, prov.model(MODEL_NAME, MODEL_VERSION, seed, note=(
                f"{solver}; out-of-sample N={ev_o.n}; marginal in greedy order"))]))
        prefix.append(a)
    if repo is not None and pending:
        AP.register_pending(repo, project.project_id, pending, plan_key)
    plan = RecoveryPlan(
        chosen=proposed, total_cost=float(sum(a.cost for a in chosen)),
        expected_cost_before=before.expected - sunk, expected_cost_after=ce.expected - sunk,
        p_on_time_before=float(np.mean(before.T_E <= ev_o.target)), p_on_time_after=float(np.mean(ce.T_E <= ev_o.target)),
        p_beats_runner_up=p_beats, runner_up=runner_up, solver=solver,
        solver_status=milp_res.status if milp_res else "greedy_only",
        greedy_action_ids=[a.action_id for a in gr.actions], oos_scenarios=ev_o.n)
    # confidence: robustness · inputs · solver
    sim = S4.simulate_energization(project, beliefs, activities, s, items=items, committed=committed)
    same = sorted(a.action_id for a in gr.actions) == sorted(a.action_id for a in (milp_plan or []))
    c_solver = 1.0 if (milp_res is not None and (milp_res.optimal or same)) else 0.8
    conf = make_confidence({"c_robust": p_better, "c_inputs": sim.confidence.score, "c_solver": c_solver},
                           "P(plan's expected advantage over the runner-up > 0, out of sample) · simulator "
                           "confidence · solver status")
    th = get_settings().thresholds
    reasons = []
    if pending:
        reasons.append(f"{len(pending)} action(s) spend money or are irreversible: human approval required")
    if chosen and p_better < th.planner_close_call:
        reasons.append(f"close call: P(plan beats the runner-up on average) = {format_pct(p_better)}")
    provs = [a.source for a in chosen] + [prov.input_ref("catalog", note=f"{len(catalog)} offers in the input "
                                                         "catalog; nothing outside it is ever proposed"),
                                          prov.model(MODEL_NAME, MODEL_VERSION, seed, note=(
                                              f"greedy N={cfg.greedy_scenarios}, MILP K={cfg.milp_scenarios} "
                                              f"({', '.join(statuses)}), out-of-sample N={ev_o.n}"))]
    return make_envelope(SPECIALIST, "recommend_recovery", project.as_of, plan, conf, provs, 0.0,
                         extra_human_reasons=reasons, warnings=notes, seed=seed)


# ----------------------------------------------------------------------------------------------- chases
@audited(SPECIALIST, "plan_chases")
def plan_chases(project: Project, beliefs: Sequence[ItemBelief], activities: Sequence[Activity],
                catalog: Sequence[Action], call_budget: int | None = None, *, items: Sequence[Item] | None = None,
                reliability=None, committed: Sequence[Action] = (), settings=None, seed: int = 0,
                forecaster=None, call_cost: float = 0.0, planner_overrides=None) -> Envelope[list[ChaseItem]]:
    cfg = planner_cfg(planner_overrides)
    call_budget = cfg.call_budget_per_day if call_budget is None else call_budget
    s = replace(S4.SimSettings.from_any(settings), shapley=False, seed=seed)
    cat, notes = prepare_alt_sources(catalog, items, project.as_of, forecaster, reliability, seed)
    done = {a.action_id for a in committed}
    candidates = [a for a in cat if a.kind != "CHASE" and a.action_id not in done]
    ev = _evaluator(project, beliefs, activities, cfg.greedy_scenarios, derive_seed(seed, "greedy"), s)
    gr = greedy(ev, candidates, project.recovery_budget, fixed=committed)
    menu = plan_menu(gr.actions, candidates, committed, project.recovery_budget)
    C = cost_matrix(ev, menu, committed)
    keys = [tuple(sorted(a.action_id for a in m)) for m in menu]
    # candidate items: top risk owners plus items with an open action
    attr = S4.attribute_risk(project, beliefs, activities, replace(s, shapley_scenarios=min(1000, s.shapley_scenarios),
                                                                   shapley_permutations=min(60, s.shapley_permutations)),
                             items=items, committed=committed).result
    top = [r.item_id for r in attr if r.shapley_cost > 0][: cfg.evoi_top_items]
    with_action = sorted({a.item_id for a in candidates if a.item_id})
    vendor_of = {it.item_id: it.vendor_id for it in items or []}
    phi = {r.item_id: r.shapley_cost for r in attr}
    F, _ = forward(ev.g, ev.D, track=False)
    out = []
    for i in dict.fromkeys(top + with_action):
        v = vendor_of.get(i)
        j = ev.g.item_onsite.get(i)
        if v is None or j is None or ev.g.nodes[j].kind == "fixed":
            continue
        if reliability is not None:
            from ers.specialists.reliability import posterior as P
            post = reliability.posterior(v)
            b, b_sd, sig = post.m, P.bias_sd(post), P.sigma_mean(post)
        else:
            b, b_sd, sig = 0.0, 0.1, 1.0
        r = evoi(C, F[:, j], b, b_sd, sig, cfg.evoi_answers, derive_seed(seed, "evoi", i), i, keys)
        if r.flips:
            alt = max(r.alt_plans, key=r.alt_plans.get)
            add = sorted(set(alt) - set(keys[0]))
            drop = sorted(set(keys[0]) - set(alt))
            change = " and ".join(([f"add {', '.join(add)}"] if add else []) + ([f"drop {', '.join(drop)}"] if drop
                                                                                 else []))
            why = (f"{i} owns {format_money(phi.get(i, 0.0))} of expected delay cost; in {r.flips} of {r.n_answers} "
                   f"simulated answers the best plan changes ({change or 'different plan'}). Expected value of the "
                   f"answer: {format_money(r.evoi)}.")
        else:
            why = (f"{i} owns {format_money(phi.get(i, 0.0))} of expected delay cost, but no plausible answer "
                   f"changes any decision: expected value of the call ≈ {format_money(r.evoi)}.")
        out.append(ChaseItem(vendor_id=v, item_id=i, stage="ON_SITE", question=f"Confirm the on-site date for {i}",
                             evoi=r.evoi, evoi_ci95=r.ci95, why=why, provenance=[
                                 prov.model(MODEL_NAME, MODEL_VERSION, seed, note=(
                                     f"EVOI over {r.n_answers} simulated answers, menu of {len(menu)} plans, "
                                     f"N={ev.n} shared scenarios"))]))
    # ties (often all ≈ $0 when no plausible answer changes the plan): ask about the biggest risk owner first
    out.sort(key=lambda c: (-round(c.evoi - call_cost, 2), -phi.get(c.item_id, 0.0), c.item_id))
    ranked = out[:call_budget]
    widths = [c.evoi_ci95[1] - c.evoi_ci95[0] for c in ranked]
    scale = max([c.evoi for c in ranked] + [1.0])
    c_mc = 1.0 - min(1.0, float(np.mean(widths)) / (2 * scale)) if ranked else 1.0
    conf = make_confidence({"c_mc": c_mc}, "1 − mean EVOI CI width / (2 · max EVOI)")
    return make_envelope(SPECIALIST, "plan_chases", project.as_of, ranked, conf,
                         [p for c in ranked for p in c.provenance] or [prov.model(MODEL_NAME, MODEL_VERSION, seed)],
                         get_settings().thresholds.planner_close_call * 0.0, warnings=notes, seed=seed)


# ----------------------------------------------------------------------------------------------- evaluate / approve
@audited(SPECIALIST, "evaluate_plan")
def evaluate_plan(project: Project, beliefs: Sequence[ItemBelief], activities: Sequence[Activity],
                  action_ids: Sequence[str], catalog: Sequence[Action], *, items: Sequence[Item] | None = None,
                  settings=None, forecaster=None, reliability=None, seed: int = 0) -> Envelope[EnergizationRisk]:
    by_id = validate_catalog(catalog, action_ids)
    acts, notes = prepare_alt_sources([by_id[i] for i in action_ids], items, project.as_of, forecaster, reliability,
                                      seed)
    env = S4.simulate_energization(project, beliefs, activities, {**(settings or {}), "seed": seed}, items=items,
                                   committed=acts)
    if notes:
        env.warnings.extend(notes)
    return env


@audited(SPECIALIST, "approve_action")
def approve_action(approval_id: str, approver: str, decision: str, idempotency_key: str, *, repo: Repo,
                   project_id: str, as_of: date | None = None) -> Envelope[ApprovalRecord]:
    rec, committed = AP.approve(repo, project_id, approval_id, approver, decision, idempotency_key)
    note = ("replayed: no change" if rec.replayed else
            f"{rec.decision.lower()}d; " + ("committed to state" if committed else "not committed"))
    conf = make_confidence({"recorded": 1.0}, "human decision recorded")
    provs = [prov.human(approval_id, note=f"{approver}: {note}")]
    return make_envelope(SPECIALIST, "approve_action", as_of or rec.ts.date(), rec, conf, provs, 0.0,
                         warnings=[note] if rec.replayed else [])
