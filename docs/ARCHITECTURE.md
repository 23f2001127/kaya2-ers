# FirstPower architecture

One Python core, many front doors. Every specialist is a package of plain functions (`input model → Envelope`).
The MCP servers, the FastAPI backend, the pipeline, the replayer and the evaluations all call those same functions;
no model logic lives in a transport layer.

## Components

```text
                 ┌────────────────────────── clients ──────────────────────────────┐
                 │ Amber / Claude Desktop / Claude Code        React dashboard (web/) │
                 └───────────────┬───────────────────────────────┬─────────────────┘
                                 │ MCP (stdio / Streamable HTTP)  │ REST + JSON (FastAPI, ers/api)
      ┌──────────────────────────▼──────────────────────┐ ┌──────▼──────────────────────────┐
      │ ers-suite: every tool + project tools            │ │ ProjectAPI: read models, approve,│
      │ ers-extractor · ers-forecaster · ers-reliability │ │ resolve, ingest, what-if, award  │
      │ ers-simulator · ers-planner · ers-award          │ │ (cached per run_id)              │
      │ (ers/mcp_servers: one registry, seven servers)   │ └──────┬──────────────────────────┘
      └──────────────────────────┬──────────────────────┘        │
                                 └──────────────┬─────────────────┘
                     ┌──────────────────────────▼───────────────────────────┐
                     │ ers/pipeline: run_pipeline · replay · project ops     │
                     └───┬──────────────┬──────────────┬──────────────┬──────┘
                         │              │              │              │
                ┌────────▼───────┐ ┌────▼──────┐ ┌─────▼──────┐ ┌─────▼──────┐
                │ specialists    │ │ schema    │ │ state store│ │ audit log  │
                │ S1–S6, pure Py │ │ Pydantic  │ │ SQLite WAL │ │ SQLite     │
                └────────┬───────┘ └───────────┘ └────────────┘ └────────────┘
                         │ language model only in S1: local Ollama model, else rule extractor (Claude opt-in)
                ┌────────▼──────────────────────────────────────────────────────────┐
                │ data/: benchmarks (cited) · generated/<project>/ (visible world)   │
                │        generated/<project>/_truth/  ← read only by ers/eval         │
                └───────────────────────────────────────────────────────────────────┘
```

| Package | Responsibility |
|---|---|
| `ers/schema` | Every shared model (`Project`, `Item`, `PromiseEvent`, `ItemBelief`, `EnergizationRisk`, `RecoveryPlan`, `Envelope`, …). Exported to `schemas/*.json`; the dashboard's TypeScript types are generated from them. |
| `ers/common` | Envelope construction, provenance constructors and validator, confidence, distributions, dates, seeded RNG streams, config (`config/*.yaml` + `ERS_*` env), guarded file IO (blocks `_truth/` outside evals). |
| `ers/specialists/extractor` (S1) | Pre-pass, backend call (Ollama / rules / Claude), quote verification against the source text, deterministic linking (tag, PO line, fuzzy description), conflict and ambiguity detection → review tasks. |
| `ers/specialists/forecaster` (S2) | Log-linear stage-duration model with empirical-Bayes vendor shrinkage, split conformal calibration, truncation for stages already running, drivers, order-by dates. |
| `ers/specialists/reliability` (S3) | Per-vendor Normal–Inverse-Gamma posterior on promise slip with horizon-scaled noise; Promise Integrity Score; promise → date distribution; fusion with S2. |
| `ers/specialists/simulator` (S4) | Dependency graph, Gaussian-copula scenario sampling, longest-path forward pass, risk metrics, criticality, Shapley attribution, what-if. |
| `ers/specialists/planner` (S5) | Action effect models, greedy and MILP sample-average approximation, out-of-sample check, EVOI chase ranking, approvals with idempotency keys. |
| `ers/specialists/award` (S6) | Risk-adjusted total cost per bid under the simulator. |
| `ers/pipeline` | `run_pipeline` (one pass over all specialists), `replay` (event stream in time order, resumable), project operations shared by MCP and API, `demo`. |
| `ers/state` | `Repo`: entities keyed by (kind, project, id) in SQLite with WAL, transactions, processed-event cursor. |
| `ers/audit` | Every tool call → caller, tool, inputs hash, output summary, sources, duration. |
| `ers/generator` | Seeded synthetic worlds: vendors, history, items, schedule, documents, event stream, catalog, hidden truth; `lint` for the data rules. |
| `ers/eval` | E1–E8 on held-out seeds; the only code allowed to read `_truth/`. |

## Data flow: one pipeline run

```mermaid
flowchart LR
  D[New documents<br/>email · transcript · letter] --> S1[S1 extract<br/>verified quotes, linked items]
  A[Actuals<br/>shipped · delivered] --> ST[(state store)]
  S1 -->|PromiseEvents| ST
  S1 -->|ambiguous| RQ[review queue]
  ST --> S3[S3 update<br/>vendor posteriors]
  S3 -->|promise → date distribution| F[fuse]
  S2[S2 forecast<br/>stage distributions] -->|outside view| F
  F -->|ItemBeliefs| S4[S4 simulate<br/>10k correlated scenarios]
  S4 -->|EnergizationRisk, Shapley| S5[S5 plan<br/>recovery + chase list]
  S5 -->|ProposedActions| H{person approves?}
  H -->|yes, idempotency key| ST
  S4 --> R[(run stored<br/>run_id = hash of inputs)]
  S5 --> R
```

1. **Ingest.** New documents arrive, or an actual happens (a stage finished, equipment delivered). The replayer
   applies each event and marks it processed in one transaction.
2. **S1 extract.** Only documents not yet extracted. Each statement becomes a `PromiseEvent` with the exact quote
   and its character span; a quote that is not in the source is rejected. Ambiguous links and conflicting
   statements open review tasks.
3. **S3 update.** Resolved promises (the actual date is now known) update each vendor's posterior. Every open
   promise becomes a date distribution adjusted for that vendor's habitual slip.
4. **S2 forecast.** Calibrated distributions for stages not yet started (truncated for running stages), fused with
   S3's inside view. Strong disagreement is flagged.
5. **S4 simulate.** Correlated scenarios through the dependency graph → P(on time), P10–P90 dates, expected delay
   cost, CVaR90, criticality, Shapley ownership in dollars with confidence intervals.
6. **S5 plan.** Recovery actions within budget (proposed, each needing approval) and the call list ranked by
   expected value of information.
7. **Human.** Approves or rejects. An approved action becomes a commitment; the next run includes its effect.
8. **Audit.** Every specialist call is logged.

**Idempotency.** `run_id` is a hash of everything the run depends on: project state, extracted events, vendor
posteriors, commitments, config and seed. The same inputs return the stored run (0.06 s) instead of recomputing;
an approval with the same idempotency key commits once. E8 kills the replayer mid-stream at random points and
checks that the restarted run ends in an identical state with no duplicates.

## Cross-cutting contracts

- **Envelope.** Every tool and API route returns `{result, confidence, needs_human, human_reason, provenance,
  warnings, …}`. The dashboard renders `provenance` as a popover on every number.
- **Provenance.** Document id with character span, transcript line, dataset row, URL with quote, or model name,
  version and inputs hash. The `Envelope` validator rejects any envelope without a source, and `needs_human`
  without a reason.
- **Confidence.** Computed from measured quantities (Monte Carlo standard error, posterior width, quote match, link
  score, plan out-of-sample margin), never from a model's opinion of itself. `needs_human` is set from thresholds in
  `config/`.
- **No fabrication.** The planner chooses only from the input catalog; S1 rejects unverified quotes; synthetic
  entities are labelled and checked by `ers lint-data`.
- **Truth isolation.** `ers/common/io.py` refuses to read `_truth/` unless the caller is in `ers.eval` or the tests.

## Front doors

| Door | Entry point | Notes |
|---|---|---|
| MCP | `ers mcp <server>` (`ers/mcp_servers/suite.py`) | Tools registered once in `tools.py`; each server exposes a subset. Inline inputs, so each works alone. |
| HTTP | `ers api` (`ers/api/app.py`) | Read models are cached per `(project, run_id)`; write routes take a lock and re-run the pipeline. |
| CLI | `ers demo · pipeline · replay · eval · generate · lint-data · schema export` | `ers/cli.py` |
| Dashboard | `web/` (Vite, React, TanStack Query, Recharts) | `/api` proxied to the backend; `npm run dev:fixtures` runs on stored JSON with no backend. |
