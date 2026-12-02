"""S4 Energization Risk Simulator: service functions (T3.4.6, MD §7.4).

    simulate_energization(project, beliefs, activities, settings)  → Envelope[EnergizationRisk]
    attribute_risk(project, beliefs, activities, settings)         → Envelope[list[ItemRisk]]
    compare_correlation(project, beliefs, activities, settings)    → Envelope[dict[mode, EnergizationRisk]]
    what_if(project, beliefs, activities, overrides, settings)     → Envelope[EnergizationRisk]
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Any

import numpy as np

from ers.audit.log import audited
from ers.common import provenance as prov
from ers.common.confidence import make_confidence
from ers.common.config import get_settings
from ers.common.dates import from_offset, to_offset
from ers.common.envelope import make_envelope
from ers.common.rng import derive_seed
from ers.common.templates import format_money, format_pct
from ers.schema import (
    Action,
    Activity,
    EnergizationRisk,
    Envelope,
    Item,
    ItemBelief,
    ItemRisk,
    Project,
    Stage,
)
from ers.specialists.simulator import metrics as M
from ers.specialists.simulator.engine import critical_mask, forward, sample_durations
from ers.specialists.simulator.graph import Graph, build_graph
from ers.specialists.simulator.shapley import CoalitionEvaluator, permutation_shapley

SPECIALIST = "simulator"
MODEL_NAME = "ers-simulator"
MODEL_VERSION = "1.0"


@dataclass
class SimSettings:
    n_scenarios: int = 10_000
    seed: int = 0
    correlation_mode: str = "copula"          # copula | independent
    shapley: bool = True
    shapley_scenarios: int = 2_000
    shapley_permutations: int = 200
    loading_scale: float = 1.0
    item_start: dict[str, float] = field(default_factory=dict)

    @classmethod
    def from_any(cls, s: SimSettings | Mapping[str, Any] | None) -> SimSettings:
        if isinstance(s, SimSettings):
            return s
        cfg = get_settings()
        base = cls(n_scenarios=cfg.simulation.n_scenarios, shapley_scenarios=cfg.shapley.scenarios,
                   shapley_permutations=cfg.shapley.permutations)
        return replace(base, **dict(s or {}))


@dataclass
class SimRun:
    """Everything one simulation produced (kept in memory for the planner and award specialists)."""

    graph: Graph
    D: np.ndarray
    F: np.ndarray
    T_E: np.ndarray
    target_off: float
    cost_per_day: float
    extra_cost: np.ndarray | None
    summary: M.Summary


def _plans_rojs(items: Sequence[Item] | None, as_of: date) -> tuple[dict[str, float], dict[str, float]]:
    plans, rojs = {}, {}
    for it in items or []:
        rec = it.stage_record(Stage.ON_SITE)
        if rec is not None and rec.planned_finish is not None:
            plans[it.item_id] = to_offset(rec.planned_finish, as_of)
        rojs[it.item_id] = to_offset(it.roj_date, as_of)
    return plans, rojs


def prepare(project: Project, beliefs: Sequence[ItemBelief], activities: Sequence[Activity], s: SimSettings,
            committed: Sequence[Action] | None = None, n: int | None = None, seed: int | None = None):
    """Graph + duration matrix (+ committed action effects)."""
    g = build_graph(beliefs, activities, project.as_of, item_start=s.item_start, loading_scale=s.loading_scale)
    n = n or s.n_scenarios
    seed = s.seed if seed is None else seed
    D = sample_durations(g, n, seed, independent=s.correlation_mode == "independent")
    cost_fn = None
    if committed:
        from ers.specialists.planner.effects import apply_actions
        ap = apply_actions(g, D, committed, seed=derive_seed(seed, "effects"))
        g, D, cost_fn = ap.graph, ap.D, ap.cost_fn
    return g, D, cost_fn


def run_sim(project: Project, beliefs, activities, s: SimSettings, committed=None, n=None, seed=None,
            shift: Mapping[str, float] | None = None, track: bool = True) -> tuple[SimRun, np.ndarray | None]:
    g, D, cost_fn = prepare(project, beliefs, activities, s, committed, n, seed)
    sh = {g.item_onsite[i]: v for i, v in (shift or {}).items() if i in g.item_onsite}
    F, arg = forward(g, D, shift=sh, track=track)
    extra = cost_fn(F) if cost_fn is not None else None
    target = to_offset(project.target_energization, project.as_of)
    T = F[:, g.energization]
    summ = M.summarize(T, target, project.delay_cost_per_day, extra)
    return SimRun(g, D, F, T, target, project.delay_cost_per_day, extra, summ), arg


def _item_risks(run: SimRun, arg, project: Project, beliefs: Sequence[ItemBelief], items, s: SimSettings
                ) -> tuple[list[ItemRisk], float, Any]:
    g = run.graph
    plans, rojs = _plans_rojs(items, project.as_of)
    crit = M.criticality(g, critical_mask(g, arg)) if arg is not None else {}
    cruc = M.cruciality(g, run.F)
    late = M.p_late_vs_roj(g, run.F, rojs)
    players = [i for i, j in g.item_onsite.items() if g.nodes[j].kind != "fixed"]
    sh = None
    plan_loss = 0.0
    if s.shapley and players:
        n_sh = min(s.shapley_scenarios, run.D.shape[0])
        A_med = {i: float(np.median(run.F[:n_sh, g.item_onsite[i]])) for i in players}
        plan = {i: plans.get(i, A_med[i]) for i in players}
        ev = CoalitionEvaluator(g, run.D[:n_sh], run.F[:n_sh], players, plan, run.target_off, run.cost_per_day)
        sh = permutation_shapley(ev, s.shapley_permutations, derive_seed(s.seed, "shapley"),
                                 get_settings().shapley.antithetic)
        plan_loss = sh.plan_loss
    phi = dict(zip(sh.players, sh.phi, strict=True)) if sh else {}
    ci = dict(zip(sh.players, map(tuple, sh.ci95), strict=True)) if sh else {}
    model_p = prov.model(MODEL_NAME, MODEL_VERSION, s.seed, note=(
        f"N={run.D.shape[0]}, {s.correlation_mode}; Shapley M={sh.n_permutations if sh else 0}, "
        f"N={sh.n_scenarios if sh else 0} (CRN, antithetic)"))
    out = []
    bel = {b.item_id: b for b in beliefs}
    for i, j in g.item_onsite.items():
        b = bel.get(i)
        provs = list(b.provenance[:4]) if b else []
        c_lo, c_hi = ci.get(i, (0.0, 0.0))
        note = (f"{i} owns {format_money(phi.get(i, 0.0))} of expected delay cost "
                f"(95% CI {format_money(c_lo)} to {format_money(c_hi)}); on the critical path in "
                f"{format_pct(crit.get(i, 0.0))} of scenarios")
        provs.append(model_p.model_copy(update={"note": note}))
        out.append(ItemRisk(
            item_id=i, shapley_cost=float(phi.get(i, 0.0)), shapley_ci95=(float(c_lo), float(c_hi)),
            criticality_index=float(np.clip(crit.get(i, 0.0), 0, 1)), cruciality=float(cruc.get(i, 0.0)),
            p_late_vs_roj=float(late.get(i, 0.0)),
            expected_arrival=from_offset(float(np.median(run.F[:, j])), project.as_of), provenance=provs))
    out.sort(key=lambda r: (-r.shapley_cost, -r.criticality_index, r.item_id))
    return out, plan_loss, sh


def _risk(project: Project, run: SimRun, item_risk: list[ItemRisk], plan_loss: float, s: SimSettings
          ) -> EnergizationRisk:
    sm = run.summary
    return EnergizationRisk(
        target=project.target_energization, p_on_time=sm.p_on_time,
        quantile_dates=M.quantile_dates(sm, project.as_of), expected_delay_days=sm.expected_delay_days,
        expected_delay_cost=sm.expected_loss, cvar90_delay_cost=sm.cvar90, plan_delay_cost=plan_loss,
        mc_standard_errors={"expected_delay_cost": sm.mcse_loss, "p_on_time": sm.mcse_p},
        item_risk=item_risk, correlation_mode=s.correlation_mode, n_scenarios=run.D.shape[0], seed=s.seed)


def _confidence(run: SimRun, item_risk: list[ItemRisk], beliefs: Sequence[ItemBelief]):
    th = get_settings().thresholds
    sm = run.summary
    c_mc = 1.0 - min(1.0, sm.mcse_loss / (0.05 * sm.expected_loss + 1.0))
    bel = {b.item_id: b.confidence for b in beliefs}
    w = np.array([max(r.shapley_cost, 0.0) for r in item_risk])
    cs = np.array([bel.get(r.item_id, 1.0) for r in item_risk])
    if w.sum() <= 0:
        w = np.array([r.criticality_index for r in item_risk])
    c_in = float((w * cs).sum() / w.sum()) if w.sum() > 0 else float(cs.mean() if cs.size else 1.0)
    conf = make_confidence({"c_mc": c_mc, "c_inputs": c_in},
                           "c_mc = 1 − min(1, MCSE(E[L]) / (0.05·E[L] + 1)) · c_inputs = loss-weighted belief "
                           "confidence")
    top = [r for r in item_risk[: th.simulator_top_k_low_conf] if r.shapley_cost > 0]
    weak = [r.item_id for r in top if bel.get(r.item_id, 1.0) < th.simulator_belief_min_conf]
    reasons = [f"top risk item(s) with low-confidence beliefs: {', '.join(weak)}"] if weak else []
    return conf, reasons


def _provs(beliefs: Sequence[ItemBelief], s: SimSettings, n: int):
    return [prov.input_ref("beliefs", note=f"{len(beliefs)} item beliefs, each with its own provenance chain"),
            prov.model(MODEL_NAME, MODEL_VERSION, s.seed,
                       note=f"N={n}, correlation {s.correlation_mode}, loadings ×{s.loading_scale:g}")]


@audited(SPECIALIST, "simulate_energization")
def simulate_energization(project: Project, beliefs: Sequence[ItemBelief], activities: Sequence[Activity],
                          settings: SimSettings | Mapping | None = None, *, items: Sequence[Item] | None = None,
                          committed: Sequence[Action] | None = None) -> Envelope[EnergizationRisk]:
    s = SimSettings.from_any(settings)
    run, arg = run_sim(project, beliefs, activities, s, committed)
    item_risk, plan_loss, _ = _item_risks(run, arg, project, beliefs, items, s)
    risk = _risk(project, run, item_risk, plan_loss, s)
    conf, reasons = _confidence(run, item_risk, beliefs)
    warnings = [] if s.shapley else ["Shapley attribution skipped (settings.shapley = false)"]
    return make_envelope(SPECIALIST, "simulate_energization", project.as_of, risk, conf,
                         _provs(beliefs, s, run.D.shape[0]), get_settings().thresholds.simulator,
                         extra_human_reasons=reasons, warnings=warnings, seed=s.seed)


@audited(SPECIALIST, "attribute_risk")
def attribute_risk(project: Project, beliefs: Sequence[ItemBelief], activities: Sequence[Activity],
                   settings: SimSettings | Mapping | None = None, *, items: Sequence[Item] | None = None,
                   committed: Sequence[Action] | None = None) -> Envelope[list[ItemRisk]]:
    s = replace(SimSettings.from_any(settings), shapley=True)
    s = replace(s, n_scenarios=max(s.shapley_scenarios, 1))
    run, arg = run_sim(project, beliefs, activities, s, committed)
    item_risk, _, sh = _item_risks(run, arg, project, beliefs, items, s)
    conf, reasons = _confidence(run, item_risk, beliefs)
    warnings = []
    if sh is not None and abs(sh.phi.sum() - sh.v_all) > 0.01 * max(abs(sh.v_all), 1.0):
        warnings.append("Shapley efficiency check failed (Σφ ≠ v(N))")
    return make_envelope(SPECIALIST, "attribute_risk", project.as_of, item_risk, conf,
                         _provs(beliefs, s, run.D.shape[0]), get_settings().thresholds.simulator,
                         extra_human_reasons=reasons, warnings=warnings, seed=s.seed)


@audited(SPECIALIST, "compare_correlation")
def compare_correlation(project: Project, beliefs: Sequence[ItemBelief], activities: Sequence[Activity],
                        settings: SimSettings | Mapping | None = None, *, items: Sequence[Item] | None = None
                        ) -> Envelope[dict[str, EnergizationRisk]]:
    s = replace(SimSettings.from_any(settings), shapley=False)
    out = {}
    confs = []
    for mode in ("independent", "copula"):
        sm = replace(s, correlation_mode=mode)
        run, arg = run_sim(project, beliefs, activities, sm)
        ir, _, _ = _item_risks(run, arg, project, beliefs, items, sm)
        out[mode] = _risk(project, run, ir, 0.0, sm)
        confs.append(_confidence(run, ir, beliefs)[0])
    conf = min(confs, key=lambda c: c.score)
    w = []
    if out["copula"].quantile_dates["p90"] > out["independent"].quantile_dates["p90"]:
        days = (out["copula"].quantile_dates["p90"] - out["independent"].quantile_dates["p90"]).days
        w.append(f"ignoring correlation understates the P90 energization date by {days} days")
    return make_envelope(SPECIALIST, "compare_correlation", project.as_of, out, conf, _provs(beliefs, s, s.n_scenarios),
                         get_settings().thresholds.simulator, warnings=w, seed=s.seed)


@audited(SPECIALIST, "what_if")
def what_if(project: Project, beliefs: Sequence[ItemBelief], activities: Sequence[Activity],
            overrides: Mapping[str, float], settings: SimSettings | Mapping | None = None, *,
            items: Sequence[Item] | None = None, committed: Sequence[Action] | None = None
            ) -> Envelope[EnergizationRisk]:
    """overrides: item_id → days its arrival shifts (e.g. {"SG-B-02": 21} = ships 3 weeks late), same scenarios."""
    s = replace(SimSettings.from_any(settings), shapley=False)
    unknown = [i for i in overrides if i not in {b.item_id for b in beliefs}]
    if unknown:
        raise ValueError(f"what_if: unknown items {unknown}")
    run, arg = run_sim(project, beliefs, activities, s, committed, shift=overrides)
    ir, _, _ = _item_risks(run, arg, project, beliefs, items, s)
    risk = _risk(project, run, ir, 0.0, s)
    conf, reasons = _confidence(run, ir, beliefs)
    provs = _provs(beliefs, s, run.D.shape[0]) + [prov.input_ref("what_if", note=", ".join(
        f"{k} {v:+g} days" for k, v in overrides.items()))]
    return make_envelope(SPECIALIST, "what_if", project.as_of, risk, conf, provs, get_settings().thresholds.simulator,
                         extra_human_reasons=reasons, seed=s.seed)


def energization_distribution(project: Project, beliefs: Sequence[ItemBelief], activities: Sequence[Activity],
                              settings: SimSettings | Mapping | None = None, *,
                              committed: Sequence[Action] | None = None, max_bins: int = 40) -> dict:
    """The simulated energization-date distribution as a histogram (same seed and samples as
    `simulate_energization` with the same settings), for charts and the timeline. Not an MCP tool."""
    s = SimSettings.from_any(settings)
    run, _ = run_sim(project, beliefs, activities, s, committed, track=False)
    return {"target": project.target_energization.isoformat(), "as_of": project.as_of.isoformat(),
            "correlation_mode": s.correlation_mode, "n_scenarios": int(run.D.shape[0]), "seed": s.seed,
            "p_on_time": run.summary.p_on_time,
            "quantile_dates": {k: v.isoformat() for k, v in M.quantile_dates(run.summary, project.as_of).items()},
            "expected_delay_cost": run.summary.expected_loss, "cvar90_delay_cost": run.summary.cvar90,
            "bins": M.histogram(run.T_E, project.as_of, run.target_off, max_bins)}


def stage_finish_bands(project: Project, beliefs: Sequence[ItemBelief], activities: Sequence[Activity],
                       settings: SimSettings | Mapping | None = None, *, committed: Sequence[Action] | None = None,
                       levels: Sequence[float] = (0.1, 0.5, 0.9)) -> dict[str, dict[str, dict[str, str]]]:
    """Simulated finish-date quantiles of every remaining item stage: {item_id: {stage: {"p10": date, ...}}}.
    Stages absorbed into an anchored milestone have no node and are omitted. For Gantt bands; not an MCP tool."""
    s = SimSettings.from_any(settings)
    run, _ = run_sim(project, beliefs, activities, s, committed, track=False)
    out: dict[str, dict[str, dict[str, str]]] = {}
    for j, nd in enumerate(run.graph.nodes):
        if nd.item_id is None or nd.stage is None:
            continue
        qs = np.quantile(run.F[:, j], levels)
        out.setdefault(nd.item_id, {})[nd.stage] = {
            f"p{round(q * 100):02d}": from_offset(float(np.ceil(v)), project.as_of).isoformat()
            for q, v in zip(levels, qs, strict=True)}
    return out
