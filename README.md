# FirstPower

*Energization Risk Suite (ERS)*

**Kaya already hears every vendor promise. FirstPower tells Amber which promises to believe, what each risk costs, and what
to do next.**

Six specialist agents, each its own MCP server, for the long-lead power and cooling equipment that decides when a
data center energizes. They read vendor emails and call transcripts, learn how far each vendor's dates can be
trusted, turn the whole project into a calibrated probability of energizing on time with a dollar cost of delay,
and recommend which recovery actions to buy and which vendor to call today. Every number carries its source.

Track 03 (Vertical Agents), Kaya AI Grand Challenge Edition 2, Student division. All project data is synthetic.

FirstPower is the product name; its engine is the Energization Risk Suite (ERS), which is why the Python package,
the command line (`ers`) and the MCP servers (`ers-*`) carry that name.

![FirstPower dashboard: energization distribution for a synthetic campus](docs/img/dashboard.png)

<sub>`uv run ers demo --seed 42 --weeks 3`: three weeks of vendor events after the first run. More pages:
[risk owners](docs/img/risk-owners.png) · [recovery plan](docs/img/recovery.png) · [chase list](docs/img/chases.png) ·
[vendors](docs/img/vendors.png).</sub>

- [Quickstart](#quickstart) · [Connect as an MCP server](#connect-as-an-mcp-server) ·
  [The six specialists](#the-six-specialists) · [Models, cost and latency](#models-cost-and-latency-per-run) ·
  [Data](#data) · [Evaluation](#evaluation-results) · [Rule compliance](#rule-compliance-checklist) ·
  [Assumptions and limitations](#assumptions-and-limitations) · [Architecture](docs/ARCHITECTURE.md)

## Quickstart

Requirements: Python 3.11+ with [uv](https://docs.astral.sh/uv/), Node.js 20.19+ for the dashboard. No API key and
no paid service is needed.

```bash
git clone https://github.com/23f2001127/kaya2-ers.git && cd kaya2-ers
uv sync
(cd web && npm install)          # dashboard (optional)
cp .env.example .env             # optional: defaults work as they are
uv run ers demo --seed 42
```

`ers demo` does the whole thing live, with nothing cached:

1. generates a fresh synthetic project from the seed (a campus with one to three halls and its long-lead items,
   vendors, purchase orders, schedule, emails and call transcripts, plus a hidden "true future" that only the
   evaluation code may read);
2. fits the lead-time forecaster (S2) and the vendor reliability model (S3) on that world's own history;
3. runs the pipeline S1 → S3 → S2 → S4 → S5 into a fresh store (`state/demo_42.db`);
4. starts the API on <http://127.0.0.1:8000> (docs at `/docs`) and the dashboard on
   <http://localhost:5173/p/proj_42/energization>, and prints the MCP connect command.

On a laptop (Windows, 7 GB RAM) steps 1–3 take about 25 seconds:

```text
FirstPower demo, seed 42 (synthetic data)
  generate world proj_42 (fresh, no cache)        5.0 s
  fit S2 lead-time model on its history           3.5 s
  fit S3 vendor reliability on its history        1.2 s
  load project into the state store               0.1 s
  run pipeline S1-S3-S2-S4-S5 (full profile)     11.9 s

  as of 2026-12-01: P(on time) 30% for target 2029-09-14; P50 2029-11-01, P80 2030-02-12
  expected delay cost $13,321,566 (CVaR90 $51,044,690)
  proposed: Expedite MTX-X-01: costs $128k, saves 60 days at the median, cuts expected delay cost by $1.60M ...
  call: Confirm the on-site date for MTX-X-01 (EVOI $168,802)
  call: Confirm the on-site date for MTX-X-02 (EVOI $73,771)
```

Useful options: `--seed N` for any other project, `--weeks 4` to also replay four weeks of incoming vendor events
(fills the timeline slider), `--profile fast`, `--no-web`, `--no-serve` (run and exit).

Other commands:

```bash
uv run ers generate --seed 7                     # a world only
uv run ers pipeline --project proj_7             # one run, printed
uv run ers replay --project proj_7 --step week   # stream events in time order (resumable after a crash)
uv run ers eval all                              # E1–E8 on held-out worlds (about 20 min, 3 worker processes)
uv run ers lint-data                             # data rules: (synthetic) labels, no real brands, cited benchmarks
uv run pytest -q                                 # unit and integration tests
```

## Connect as an MCP server

Seven servers share one Python core: one per specialist (`ers-extractor`, `ers-forecaster`, `ers-reliability`,
`ers-simulator`, `ers-planner`, `ers-award`) and `ers-suite`, which has every tool plus the project tools.
Transports: stdio and Streamable HTTP.

```bash
uv run ers mcp suite                                  # stdio
uv run ers mcp simulator                              # a single specialist
uv run ers mcp suite --transport http --port 8765     # http://127.0.0.1:8765/mcp
```

**Claude Code** (pointing at the demo store, so the agent sees the same project as the dashboard; `ers demo` prints
this line with your paths filled in):

```bash
claude mcp add ers-suite -e ERS_DB_PATH=/abs/path/to/repo/state/demo_42.db -- uv run --directory /abs/path/to/repo ers mcp suite
```

Or copy `.mcp.json.example` to `.mcp.json` and set the repository path.

**Claude Desktop** (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "ers-suite": {
      "command": "uv",
      "args": ["run", "--directory", "C:/path/to/repo", "ers", "mcp", "suite"],
      "env": { "ERS_DB_PATH": "C:/path/to/repo/state/demo_42.db" }
    }
  }
}
```

Then ask, for example: *"What's our probability of energizing proj_42 on time, and what's driving the risk? Cite
sources."* or *"We have $300k for proj_42. What should we do, and who should I call today?"*

Every tool returns the same `Envelope`: `result`, `confidence` (a score with the measured components behind it),
`needs_human` with a reason, and `provenance` (document and character span, dataset row, URL, or model and
inputs hash). Every tool also accepts its inputs inline, so each specialist works on its own, without our store or
the other specialists. Every call is written to the audit log.

## The six specialists

JSON Schemas for every input and output are in [`schemas/`](schemas/) (39 models, generated from the Pydantic
types by `uv run ers schema export`).

| # | Server | Tools | Takes | Returns | Method |
|---|---|---|---|---|---|
| S1 | `ers-extractor` | `extract_promises`, `link_reference` | a document (email, call transcript, letter); open PO lines | `ExtractionResult`: `PromiseEvent`s, each with a verified quote and character span, linked to an item; rejected statements; review tasks | local LLM (Ollama) or rule extractor proposes; code verifies every quote against the source and links deterministically by tag, PO line and fuzzy description |
| S2 | `ers-forecaster` | `forecast_lead_time`, `order_by_date`, `explain_forecast`, `fit_forecaster` | items with features (category, vendor, region, size) | `ItemForecast`: a calibrated distribution per stage, P50/P80/P90 dates, drivers; `OrderByResult` | log-linear model with empirical-Bayes shrinkage by vendor, split conformal calibration per stage |
| S3 | `ers-reliability` | `score_vendor`, `adjust_promise`, `fuse_belief`, `update_with_actual` | a vendor's promise history; an open promise; S2's forecast | `VendorReliability` (bias, noise, Promise Integrity Score, label), `DateDistribution`, `ItemBelief` | Normal–Inverse-Gamma posterior on each vendor's slip (forecast-evolution model: noise grows with horizon); precision-weighted fusion of the vendor's adjusted promise with S2's outside view |
| S4 | `ers-simulator` | `simulate_energization`, `attribute_risk`, `compare_correlation`, `what_if` | item beliefs; the project dependency graph; delay cost per day | `EnergizationRisk`: P(on time), P10–P90 dates, E[delay cost], CVaR90, criticality, Shapley risk ownership in dollars with CIs | 10,000 Monte Carlo scenarios with a Gaussian copula (factory, commodity and logistics factors); longest path; Shapley values by antithetic permutation sampling with common random numbers |
| S5 | `ers-planner` | `recommend_recovery`, `plan_chases`, `evaluate_plan` | beliefs; the action catalog (expedite, air freight, re-source, resequence, temporary power); budget | `RecoveryPlan` with actions to approve, each priced and checked on fresh scenarios; `ChaseItem`s ranked by EVOI | sample-average approximation: greedy and a MILP (HiGHS) over sampled scenarios, out-of-sample check; expected value of information per vendor question |
| S6 | `ers-award` | `risk_adjusted_award` | bids (price, promised lead time, vendor) | `AwardRecommendation`: each bid's price + E[delay cost] + risk premium, P(beats runner-up) | total risk-adjusted cost under the same simulator; a risk-aversion λ on CVaR |

`ers-suite` adds project tools over the state store: `run_pipeline`, `get_latest_run`, `get_project_status`,
`list_review_tasks`, `resolve_review_task`, `approve_action`, `ingest_document`, `recommend_for_project`,
`what_if_for_project`, `vendor_report`, `award_for_project`. Spending actions are only proposed; they commit after a
person approves them (`approve_action`, idempotent by key).

The same functions serve the dashboard (`web/`, React) through a FastAPI backend: energization distribution and
timeline, risk owners (Shapley vs criticality), item detail (stage bands, promise drift, evidence), vendors,
recovery plan (approve → re-simulate), chase list, award, review queue and audit log. Every number on screen opens
its source.

## Models, cost and latency per run

| Part | Model | Where it runs | Cost |
|---|---|---|---|
| S1 extraction | `qwen2.5:3b` through [Ollama](https://ollama.com) when it is running (`ollama pull qwen2.5:3b`); otherwise `rules-v1`, a no-model rule extractor | this machine | $0 |
| S1 (opt-in only) | Claude through the Anthropic API, if `ERS_LLM_BACKEND=anthropic` and a key are set | Anthropic | paid; not used anywhere in this repo's results |
| S2–S6 | statistics and optimization written here (NumPy, SciPy, HiGHS); no language model | this machine | $0 |

Measured by eval E7 (3 held-out worlds, one process, a Windows laptop with 7 GB RAM, rule extractor):

| | Fast profile | Full profile |
|---|---|---|
| Scenarios | 3,000 | 10,000 |
| Pipeline, end to end | 3.4 s | 7.9 s |
| Pipeline excluding Shapley | 3.0 s | 4.9 s (max 6.0 s) |
| Re-run with unchanged inputs (cached by inputs hash) | 0.06 s | 0.06 s |
| LLM tokens and cost per run | 0, $0 | 0, $0 |

First fit of S2 + S3 on a world's history: 3.6 s (once per process). Per-tool latency (p50 / p95):
`forecast_lead_time` 4 / 5 ms, `adjust_promise` 13 / 17 ms, `extract_promises` 3 / 100 ms,
`simulate_energization` 350 / 3,680 ms, `attribute_risk` 484 / 738 ms, `recommend_recovery` 1.2 / 2.2 s,
`plan_chases` 0.9 / 1.4 s. Full table: [`reports/e7/table.md`](reports/e7/table.md). Latency with the local
`qwen2.5:3b` model was not measured for these numbers; it adds model time per document but still costs nothing.

## Data

Kaya's rules forbid confidential client data, and no public dataset of vendor promise histories exists, so ERS runs
on **synthetic project worlds** from a seeded generator. Each world has a visible part (what a project team would
have: items, POs, schedule, vendor history, emails, call transcripts) and a hidden truth (`_truth/`: true durations,
true vendor biases, planted shocks) that only `ers/eval` may read; a guard in `ers/common/io.py` enforces it.

- Vendors are `Vendor-A (synthetic)` … `Vendor-O (synthetic)`, contacts are role labels, e-mail domains use the
  reserved `.example` TLD, and items have generic specs, never model numbers.
- Market lead times come from cited public sources in [`data/benchmarks/lead_times.yaml`](data/benchmarks/lead_times.yaml)
  (URL and quote per category). Categories without a credible source are marked `assumption: true`.
- The truth deliberately differs from the models (heavier tails, vendors that reveal slips late, a planted factory
  shock), so a good score is not the generator agreeing with itself.

How the worlds are built, every assumption and every known simplification: [`docs/DATASET.md`](docs/DATASET.md).

## Evaluation results

`uv run ers eval all` runs eight evaluations on **50 held-out worlds** (seeds 10000+, never used in development).
Decision quality is scored on each world's true future: actions take effect with their true outcomes (did the
expedite actually work, how long the air freight really took). Details per eval: `reports/eN/table.md`.

| Eval | Pass bar | Result |
|---|---|---|
| E1 Calibration | **PASS** | Stage-duration ranges (conformal) cover 50% / 80% / 91% at nominal 50 / 80 / 90 (uncalibrated: 78% at 80). 80% of projects energize by ERS's P80 date. Vendor promises were exactly right 2% of the time and late 70%. |
| E2 Bias recovery | **PASS** | Each vendor's true slip recovered with r = 0.997 (582 vendors with ≥ 8 observations); reliability labels 96% correct, 99% when decisive; 90% intervals cover the truth 91% of the time. |
| E3 Decision quality | **PASS** | Mean realized cost $16.48M with ERS vs $20.76M doing nothing and $18.24M for the best heuristic; worst-10% cost $59.88M vs $69.77M. ERS captures 75% of the saving available with perfect hindsight. |
| E4 Attribution sanity | **PASS** | 96% of exact Shapley values fall inside the estimator's 95% CI on 8-item stress networks; the dollars add up to the total (error 6e-16). The most critical item is not the biggest risk owner in 35% of projects. |
| E5 Value of information | **PASS** (tie) | With 3 calls, EVOI calls lead to $16.13M mean realized cost, the same as calling the latest items, vs $16.45M for random calls and $16.48M for none. |
| E6 Extraction | **PASS** | Precision 1.00, recall 1.00, link accuracy 0.997, 0% unverified quotes over 9,591 documents (template text: an upper bound). |
| E7 Performance and cost | **PASS** | Full pipeline 7.9 s (4.9 s without Shapley), unchanged re-run 0.06 s, $0 per run. |
| E8 Resilience | **PASS** | 5/5 runs killed mid-stream and restarted end in the identical state, with no duplicate actions. |

<table>
<tr>
<td><img src="reports/final/e1_coverage_stage.png" alt="E1: stage-interval coverage against nominal"></td>
<td><img src="reports/final/e2_bias_scatter.png" alt="E2: recovered vendor bias against true bias"></td>
</tr>
<tr>
<td><img src="reports/final/e3_realized_cost.png" alt="E3: realized cost by policy on the true future"></td>
<td><img src="reports/final/e4_criticality_vs_shapley.png" alt="E4: criticality against Shapley risk ownership"></td>
</tr>
</table>

What the passes do not show:

- **E3:** ERS still costs more than doing nothing on 40% of worlds, mostly temporary-power rentals that did not pay
  off in that particular future. The heuristics do worse than nothing on 84–88%.
- **E5:** it passes as a tie. The information that changes plans sits in one or two transformers, and "call the
  latest items" asks about those too. Simulated answers are honest, so this is the value of the right question,
  not of a perfect vendor.
- **E6:** the documents come from templates the rule extractor was written against, so these are upper bounds, not
  evidence about free-form vendor email.
- **E4:** on the generated projects the cost sits in one or two items, which makes the exact check nearly trivial;
  the 8-item stress networks are what test the estimator.

## Rule compliance checklist

**Track 03**

| Rule | How FirstPower complies | Where |
|---|---|---|
| A suite of specialists procurement teams would use | Six specialists from award to energization; the output is an action list (whom to call today, what to approve, what it costs) | [specialists](#the-six-specialists) |
| Specialists work together, each output feeding the next | S1 → S3 → S2 → S4 → S5/S6 through one shared format; `run_pipeline` | `ers/pipeline/run.py` |
| Add specialists not on the list | S3 Promise Reliability and S5 Recovery & Chase are new | `ers/specialists/` |
| Callable by another agent and works on its own | One MCP server per specialist plus `ers-suite`; every tool takes inline inputs | `ers/mcp_servers/` |
| Structured input, structured output | Pydantic models, JSON Schema in `schemas/`, `Envelope` on every tool | `ers/schema/` |
| Sources for every answer | `provenance` on every envelope, enforced by a validator; quotes carry the character span | `ers/common/provenance.py` |
| Confidence score; hand off when unsure | Confidence from measured quantities (Monte Carlo error, posterior width, quote match), never an LLM's self-report; `needs_human` from thresholds in `config/` | `ers/common/envelope.py` |
| Never make things up | Synthetic names labelled `(synthetic)`; no model numbers; quotes not found in the source are rejected (E6: 0%); the planner chooses only catalog actions | `ers lint-data`, `ers/specialists/planner/` |
| No built-in answers; works on new inputs | Fresh worlds from any seed; `ers demo` regenerates and runs live; evals on held-out seeds | `ers/generator/` |
| README, setup, models named, cost and time per run | This file; measured by E7 | [models](#models-cost-and-latency-per-run) |
| Shared data formats | One schema package used by every specialist, the API and the dashboard (TypeScript types generated from it) | `ers/schema/`, `web/src/types/` |
| Public sources and sample data, cited, dataset explained | `data/benchmarks/lead_times.yaml`, `docs/DATASET.md` | [data](#data) |

**Every track**

| Rule | Compliance |
|---|---|
| Structured output (JSON) | `Envelope` on every tool and API route |
| Runs as an MCP server | Seven servers; stdio and Streamable HTTP |
| Sources for every answer | Document and character span, call-transcript line, dataset row, URL, or model and inputs hash |
| Confidence score and human hand-off | Every envelope; spending actions always need approval |
| No invented vendors, products, model numbers or sources | As above |
| README with simple setup | `uv sync` and `uv run ers demo` |
| AI models named, with cost and response time | [Models, cost and latency](#models-cost-and-latency-per-run) |

## Assumptions and limitations

**Assumptions**

- **Delay cost per day** is an input. Published estimates run from about $0.5M per day to "up to $1M per day", and
  reported tenant penalty demands higher; the synthetic projects draw $150k–$400k per day (proj_42: $160k), so the
  dollar figures are conservative and scale linearly with this input.
- **Recovery budget** is delay cost × 15–30 days (proj_42: $4.0M).
- **Lead-time spreads** (P90/P50) are assumed where no source gives one; UPS, chiller and busway medians are
  assumptions (see the table in `docs/DATASET.md`). The benchmark sources still need a final check by a person.
- **Action effects** (expedite success rate and days saved, air-freight time, alternate-source chain, temporary
  power rental) come from the catalog in each world, not from market data.
- **Correlation loadings** (factory 0.4, commodity 0.25, logistics 0.2) are assumptions; `compare_correlation` shows
  how much they matter.

**Limitations**

- All results are on synthetic worlds. They show that the method recovers what it should when the truth is known;
  they are not evidence about any real project or vendor.
- Extraction is measured on template documents. Real email needs the local LLM backend, which was not part of the
  measured runs.
- Vendor answers in the EVOI evaluation are honest; real answers can be wrong or strategic.
- One manufacturer per vendor, factory shocks per half-year, and template documents are simplifications of the
  generator (`docs/DATASET.md`).
- The decision model minimizes expected cost; it does not model contract penalties, vendor relationships or the
  politics of escalation. A person approves every spending action.
- Multimodal input (call recordings → speech-to-text) is not built; transcripts arrive as text.

## Repository layout

```text
ers/            Python package: schema, specialists (S1–S6), pipeline, state, audit, MCP servers, API, evals, CLI
web/            React dashboard (Vite, TypeScript, Tailwind, Recharts)
schemas/        JSON Schema for every shared model
data/           benchmarks (cited); generated/ worlds are created locally and not committed
reports/        evaluation tables and figures (reports/final/ for the summary)
docs/           ARCHITECTURE.md, DATASET.md, master document, plain-language guide
config/         thresholds and model settings
tests/          unit and integration tests
```

## Team

Antareep, Preeti and Muskan (Student division).
