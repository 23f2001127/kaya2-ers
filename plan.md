# plan.md: Build Plan for Coding Agents

**Project:** FirstPower, the Energization Risk Suite (ERS): a Track 03 suite of six MCP specialist agents for Kaya AI's Amber.
**Deadline:** Sun 6 Dec 2026 (submission). **Feature freeze:** Fri 4 Dec 23:59.
**Source of truth:** `docs/01_MASTER_DOCUMENT.md`, cited below as **MD §x**. Plain-language companion: `docs/02_PLAIN_LANGUAGE_GUIDE.md`.

> **Agent: read this whole section (§0) before writing any code.** Then read MD §1, §5, §6 and §8, and the MD §7 subsection for the specialist you are building. If this file and the MD disagree, stop and ask the human; don't guess.

---

## 0. Read-me-first for coding agents

### 0.1 What we're building (context in 10 lines)
- A data center's **energization date** (permanent power on) is set by 30–60 long-lead items (switchgear, transformers, generators, UPS, chillers).
- Vendors send promised dates; promises are often optimistic and correlated.
- ERS has six specialists, each a pure-Python service exposed as its own **MCP server**, plus a combined suite server:
  - **S1 Extractor**: emails → verified promise events (the only LLM user).
  - **S2 Forecaster**: calibrated lead-time distributions.
  - **S3 Reliability**: vendor bias posterior, Promise Integrity Score, fusion.
  - **S4 Simulator**: copula Monte Carlo → P(on time), E[delay cost], Shapley risk split.
  - **S5 Planner**: recovery actions (greedy + MILP) and chase list (EVOI).
  - **S6 Award**: price + expected delay cost.
- A **synthetic world generator** with hidden truth supplies the data. A **React dashboard** shows results. **Evals** prove calibration, bias recovery and decision quality.

### 0.2 Golden rules (violating any of these is a bug)
1. **Schema-first.** Every function boundary takes and returns Pydantic models from `ers/schema/`. Every tool returns an `Envelope` (MD §6.2).
2. **Provenance is mandatory.** Every `Envelope`, `DurationDistribution`, `PromiseEvent`, `ItemRisk`, `ProposedAction`, `ChaseItem` and `AwardRecommendation` has a non-empty `provenance` list. Validators enforce it, and tests check it.
3. **Confidence is computed, never asked.** Use the formulas in MD §7.x. Never use an LLM's self-reported confidence.
4. **`needs_human`** is set from thresholds in `config/thresholds.yaml`, never hard-coded constants.
5. **No fabrication.**
   - Synthetic names end with `(synthetic)` or use `Vendor-X` labels.
   - No model or part numbers.
   - The planner and award specialists choose only among catalog actions and bids given in input.
   - The extractor drops any quote not found in the source text.
6. **No built-in answers.** No cached results, no demo caches, no hard-coded outputs, no `if seed == 42`. Everything is computed from inputs.
7. **Truth is off-limits.** Only `ers/eval/` may read `data/generated/*/_truth/`. All other loaders must call `ers.common.io.guard_path()`, which raises `TruthAccessError` on `_truth`.
8. **Determinism.** Every stochastic function takes `seed: int` or an `np.random.Generator`. Same inputs + seed → identical outputs.
9. **Idempotency.** Every state-changing operation (approve, commit, update_with_actual, processing an event) takes an idempotency key and is a no-op on repeat.
10. **Vectorize Monte Carlo.** Arrays are shaped `(n_scenarios,)` or `(n_scenarios, n_nodes)`. Never loop over scenarios in Python.
11. **Pure maths, thin transport.** Maths modules have no DB, HTTP or MCP imports. Services (`service.py`) adapt schema in/out. MCP and FastAPI only call services.
12. **Secrets.** Read `ANTHROPIC_API_KEY` from env. Never log it, never commit `.env`.
13. **Windows-friendly.** Use `pathlib`; no shell-specific scripts in the core; CLI via `uv run`.
14. **Tests with every module.** Write tests first where formulas exist (hand-checkable cases). `uv run pytest` must pass before any merge.
15. **Templated rationales.** Human-readable explanations are built from computed numbers with templates in `ers/common/templates.py`. No free-form LLM text in outputs (except inside S1, where extraction is verified).
16. **Ask, don't invent,** when a spec is ambiguous. Leave a `# TODO(spec):` note and tell the human.

### 0.3 How to work
- Do one task ID at a time (below). For each task: read the referenced MD sections → write tests → implement → run `uv run ruff check . && uv run pytest -q` → commit with message `T<id>: <summary>`.
- **Branches.** `master` holds only the frozen docs and stays untouched until the final merge. Each person works on their own branch (`antareep`, `preeti`, `muskan`) and pushes **only their own tasks** to it. Never push to someone else's branch, and never push to `master`.
- **Using a teammate's work.** When you need code a teammate owns (e.g. the schema), merge their branch into yours: `git fetch && git merge origin/<name>`. Don't copy-paste their files.
- **Final merge.** At the end, the team compares the branches part by part (tests and evals decide) and merges the best version of each part into `master`.
- When a task is done, tick its box in this file in the same commit.

### 0.4 Owners
`[A]` Antareep (maths/ML) · `[P]` Preeti (platform/agents) · `[M]` Muskan (frontend/data/story). Agents act on behalf of the owner of the task they are given.

---

## 1. Environment and commands

```bash
# Prereqs: Python 3.11+, uv, Node 20+, git
uv init --package ers            # (T0.1 only; afterwards just `uv sync`)
uv sync
cp .env.example .env             # then set ANTHROPIC_API_KEY
uv run pytest -q
uv run ers generate --seed 42 --out data/generated     # make a world
uv run ers pipeline --project proj_42                    # run all specialists once
uv run ers replay --project proj_42 --until 2027-01-15   # stream events day by day (resumable)
uv run ers api                                            # FastAPI on :8000
uv run ers mcp suite --transport stdio                    # MCP suite server (also: extractor|forecaster|reliability|simulator|planner|award)
uv run ers mcp suite --transport http --port 8765         # Streamable HTTP
uv run ers eval e1 --seeds 10000-10049                    # evals e1..e8 → reports/
uv run ers demo --seed 42                                 # generate + pipeline + api (+ prints dashboard URL)
cd web && npm install && npm run dev                      # dashboard on :5173
```

**Python dependencies** (add with `uv add`; pin via `uv.lock`): `pydantic>=2`, `numpy`, `scipy`, `pandas`, `scikit-learn`, `rapidfuzz`, `dateparser`, `anthropic`, `mcp`, `fastapi`, `uvicorn`, `pyyaml`, `typer`, `matplotlib`, `jinja2`, `orjson`. Dev: `pytest`, `ruff`, `hypothesis` (optional).
**MILP solver:** use `scipy.optimize.milp` (HiGHS backend, already in scipy). Only fall back to `highspy`/`pulp` if needed.
**Frontend:** React, Vite, TypeScript, Tailwind, Recharts (or ECharts), TanStack Query.

---

## 2. Repository layout (create exactly this)

```
.
├─ plan.md  README.md  pyproject.toml  uv.lock  .env.example  .gitignore  .mcp.json.example
├─ config/settings.yaml  config/thresholds.yaml
├─ docs/01_MASTER_DOCUMENT.md  docs/02_PLAIN_LANGUAGE_GUIDE.md  docs/DATASET.md  docs/ARCHITECTURE.md
├─ schemas/                                  # exported JSON Schemas (generated)
├─ data/benchmarks/lead_times.yaml  data/templates/  data/generated/
├─ state/                                    # sqlite db (gitignored)
├─ reports/                                  # eval outputs (gitignored except final)
├─ ers/
│  ├─ __init__.py  cli.py
│  ├─ schema/      __init__.py core.py dist.py evidence.py risk.py actions.py envelope.py export.py
│  ├─ common/      dist.py dates.py provenance.py confidence.py config.py rng.py io.py errors.py templates.py
│  ├─ state/       db.py repo.py migrations.sql idempotency.py
│  ├─ audit/       log.py
│  ├─ generator/   world.py vendors.py schedule.py durations.py promises.py history.py documents.py catalog.py events.py cli.py
│  ├─ specialists/
│  │  ├─ extractor/   prepass.py llm.py verify.py link.py conflicts.py service.py
│  │  ├─ forecaster/  features.py model.py conformal.py truncation.py orderby.py drivers.py service.py
│  │  ├─ reliability/ posterior.py integrity.py momentum.py fuse.py service.py
│  │  ├─ simulator/   graph.py copula.py engine.py metrics.py shapley.py service.py
│  │  ├─ planner/     effects.py greedy.py milp.py evaluate.py evoi.py approvals.py service.py
│  │  └─ award/       service.py
│  ├─ pipeline/    run.py beliefs.py replay.py
│  ├─ mcp_servers/ base.py extractor.py forecaster.py reliability.py simulator.py planner.py award.py suite.py
│  ├─ api/         app.py routes_*.py
│  └─ eval/        e1_calibration.py e2_bias.py e3_decisions.py e4_shapley.py e5_evoi.py e6_extraction.py e7_perf.py e8_resilience.py plots.py
├─ web/            (Vite React app)
├─ tests/          unit/<module>/test_*.py  integration/test_*.py  fixtures/
└─ scripts/
```

---

## 3. Phase 0: Scaffold (D0–D1 morning) `[P]`

- [ ] **T0.1** Create the repo layout (§2), `pyproject.toml` with `[project.scripts] ers = "ers.cli:app"` (Typer), ruff config (line length 110), pytest config.
- [ ] **T0.2** `.gitignore`: `.env`, `state/`, `data/generated/*` (except `data/generated/proj_42/` if we decide to commit one demo seed), `reports/*` (except `reports/final/`), `node_modules/`, `__pycache__/`.
- [ ] **T0.3** `.env.example` with `ANTHROPIC_API_KEY=`, `ERS_LLM_MODEL=claude-opus-5-5`, `ERS_DB_PATH=state/ers.db`.
- [ ] **T0.4** `config/settings.yaml` (defaults below) and `config/thresholds.yaml` (MD §8.2). `ers/common/config.py` loads both into a Pydantic `Settings`.
  ```yaml
  simulation: {n_scenarios: 10000, float32: true}
  copula: {loadings: {factory: 0.4, commodity: 0.25, logistics: 0.2}}
  shapley: {permutations: 200, scenarios: 2000, antithetic: true}
  planner: {greedy_scenarios: 4000, milp_scenarios: 300, milp_time_limit_s: 60, oos_scenarios: 10000, call_budget_per_day: 5, evoi_answers: 16, evoi_top_items: 15}
  forecaster: {split: [0.6, 0.2, 0.2], mondrian_min_rows: 30, levels: [0.5, 0.8, 0.9]}
  reliability: {kappa0: 4.0, a0: 2.0, b0: 1.0, tol: 0.05, min_obs: 3}
  llm: {model_env: ERS_LLM_MODEL, max_tokens: 16000}
  ```
- [ ] **T0.5** `ers/cli.py` Typer app with stub subcommands: `generate, pipeline, replay, api, mcp, eval, demo, export-schemas`.
- [ ] **T0.6** CI script `scripts/check.ps1` and `scripts/check.sh`: `uv run ruff check . && uv run pytest -q`.
- [x] **T0.7** Vite React TS app in `web/` with Tailwind and Recharts, a router with 8 empty pages (MD §11). `[M]`

**Done when:** `uv run ers --help` lists the commands, `uv run pytest` passes (empty), and `npm run dev` shows 8 page routes.

---

## 4. Phase 1: Schema and common utilities (D1, frozen 12:00) `[P]+[A]`

- [ ] **T1.1** Implement every model in **MD §6** exactly (`ers/schema/*.py`): `Project, Vendor, EquipmentCategory, Item, Activity, Stage, StageRecord, DurationDistribution, DateDistribution, CalibrationInfo, Document, PromiseEvent, LinkResult, Provenance, Confidence, StageBelief, ItemBelief, EnergizationRisk, ItemRisk, Action, RecoveryPlan, ProposedAction, ChaseItem, Envelope[T]`, plus:
  - `ExtractionResult{events, review_tasks, rejected: list[RejectedExtraction]}`
  - `ReviewTask{task_id, kind, reason, refs, created_at, status}`
  - `ItemForecast{item_id, stages: dict[Stage, DurationDistribution], drivers: DriverBreakdown, data_sufficiency: dict}`
  - `DriverBreakdown{baseline_days, effects: list[{feature, multiplier, note, provenance}]}`
  - `OrderByResult{item_id, confidence_level, order_by: date, chain: DurationDistribution}`
  - `VendorReliability{vendor_id, n_obs, n_eff, bias_mean, bias_ci90, sigma_mean, pis, label, momentum: {...}, summary}`
  - `Bid{bid_id, vendor_id, price, quoted_lead_time_days | quoted_date, source: Provenance}`
  - `AwardRecommendation{recommended_bid_id, ranking: list[{bid_id, price, exp_delay_cost, cvar90, trc, p_best}], reasons: list[str]}`
  - `ApprovalRecord{approval_id, action_id, approver, decision, ts, idempotency_key}`
  - `PipelineResult{risk, plan, chases, review_tasks, run_id}`
  - `StatusSummary`
  - `LLMUsage{model, input_tokens, output_tokens, est_cost_usd}`
- [ ] **T1.2** Validators:
  - non-empty `provenance` where required (rule 2);
  - `DurationDistribution.quantiles` must contain keys `p05,p10,p25,p50,p75,p80,p90,p95` and be monotone non-decreasing;
  - `Vendor.display_name` must end with `(synthetic)` when `is_synthetic`;
  - `Item.description` must not match a model-number regex (`\b[A-Z]{1,4}-?\d{3,}[A-Z0-9-]*\b`, which warns and rejects in strict mode).
- [ ] **T1.3** `ers schema export` → writes `schemas/<Model>.json` for every model. Muskan's UI types are generated from these with `json-schema-to-typescript`.
- [ ] **T1.4** `[A]` `ers/common/dist.py`: one runtime class `Dist` built from a `DurationDistribution`:
  - `ppf(u: np.ndarray) -> np.ndarray`, `cdf(x)`, `sample(n, rng)`, `mean()`, `std()`, `quantiles()`;
  - `truncate_below(e)`: conditional on > e, via inverse-CDF on `[F(e), 1]`, returning the remaining duration `y − e`;
  - families: `point`, `lognormal`, `shifted_lognormal`, `student_t` (floored at `lower_bound`), `quantile_table` (monotone linear interpolation in u-space between given quantiles; log-linear tail extrapolation beyond p05/p95 using the slope of the last two points on log scale);
  - helpers: `from_lognormal(mu, sigma, provenance)`, `from_samples(samples, provenance)` (fills quantiles + moments).
  - **Tests:** lognormal ppf vs scipy; quantile_table round-trip; truncation mean > e; monotonicity (hypothesis).
- [ ] **T1.5** `ers/common/dates.py`: `to_offset(date, anchor) -> float`, `from_offset(float, anchor) -> date`, business-day helper `last_business_day_of_month`.
- [ ] **T1.6** `ers/common/provenance.py` (constructors: `doc(doc_id, span, line, quote)`, `row(path, ids)`, `bench(url, quote)`, `model(name, version, seed)`, `input(ref)`), `confidence.py` (`make_confidence(components: dict, basis: str) -> Confidence`, product rule), `templates.py` (string templates with `format_money`, `format_days`).
- [ ] **T1.7** `ers/common/io.py`: `guard_path(p)` raises `TruthAccessError` if any path part == `_truth` and the caller is not `ers.eval` (check via an explicit `allow_truth=True` parameter used only by eval code). JSON/CSV loaders use it.
- [ ] **T1.8** `ers/state/`:
  - SQLite schema (tables in MD §8.5);
  - `Repo` class with typed get/put for each entity (stored as JSON blobs + key columns);
  - `idempotency.py`: `once(key) -> bool` backed by the `processed_events` table.
  - **Tests:** put/get round-trip; `once` returns True then False.
- [ ] **T1.9** `ers/audit/log.py`: decorator `@audited(specialist, tool)` that wraps a service function, measures `timing_ms`, hashes input (sha256 of canonical JSON), and writes an audit row (fields in MD §8.6). It must not swallow exceptions; it logs them and re-raises.

**Done when:** all models import; `ers schema export` works; dist tests pass; the schema PR is approved by both [A] and [P] **by 12:00 D1**. After that, changes need both owners plus an MD §19 log entry.

---

## 5. Phase 2: World generator (D1) `[A]` truth model, `[M]` structure/templates

Spec: **MD §9**. Output folder layout in MD §9.2. Every generated entity has `is_synthetic=True` and a synthetic name.

- [x] **T2.1** `[M]` `data/benchmarks/lead_times.yaml`, schema in MD §9.4. Fill each category; open each URL and copy the exact quote; set `verified_by`. Unknown categories → `assumption: true` with reasoning. **No number without a source or an `assumption` flag.**
- [x] **T2.2** `[A]` `generator/durations.py`: per (category, stage) lognormal from the benchmarks (median → `mu = ln(median_days)`; `sigma = ln(p90/p50)/1.2816`); feature multipliers; manufacturer effect `u_m ~ N(0, 0.1²)`; correlated sampling via the same copula as S4 (reuse `simulator/copula.py` once it exists; until then a local implementation with the same signature). The *true* loadings are drawn around the defaults (±0.1).
- [x] **T2.3** `[A]` `generator/vendors.py`:
  - 8–15 vendors;
  - categories, 1–2 factories each;
  - `b_v ~ N(0.10, 0.08²)`, with forced archetypes: honest (|b| < 0.02), strong optimist (b ≈ 0.25), padder (b ≈ −0.10);
  - `σ_v ~ U(0.6, 1.6)`;
  - 20% "late-revealing" vendors, whose bias grows as the remaining horizon shrinks (e.g. `b_eff = b_v·(1 + 0.5·(1 − h/h0))`).
- [x] **T2.4** `[M]` `generator/schedule.py`:
  - halls (1–3) and item counts per hall (MD §9.3);
  - tags `<CAT>-<HALL>-<NN>` (e.g. `SG-B-02`, `TX-A-01`, `GEN-A-04`, `UPS-B-03`, `CH-A-02`, `BW-A-01`, `MTX-C-01` for campus);
  - activities: construction readiness per hall, install per item, commissioning L2–L5 per hall system, utility `EXTERNAL`, `ENERGIZATION` milestone (Hall-A);
  - ROJ dates = install start − buffer;
  - set `D` by binary search so the baseline P(on time) is in [0.35, 0.70] (calls the simulator once S4 exists; before then, use a heuristic).
- [x] **T2.5** `[A]` `generator/promises.py`: for each item milestone, promise times ~ Poisson (every 14–42 days) from order to completion; each promise `p = true_date − b_eff·h − σ_v·sqrt(h)·ε` (MD §9.3 step 4). Record `(stated_at, promised_date, actual_date)`.
- [x] **T2.6** `[A]` `generator/history.py`: simulate 6–12 past projects with the same vendors → `history/orders.csv` (columns: `project_id,item_id,category,custom_design,voltage_class,rating_bucket,quantity,manufacturer_id,vendor_id,order_date,<stage>_days...`) and `history/promises.csv` (`project_id,item_id,vendor_id,stage,stated_at,promised_date,actual_date`).
- [x] **T2.7** `[M]` `data/templates/` (Jinja2), **≥ 40 templates** across EMAIL, CALL_TRANSCRIPT (with `[mm:ss]` timestamps), VENDOR_LETTER. The mix:
  - date styles: explicit / relative / vague;
  - reference styles: tag / PO line / description only;
  - conditional, retraction, thread replies, conflicting updates;
  - 10% irrelevant chatter.
  - Each template declares which slots it fills.
  - Footer on every document: `-- SYNTHETIC DOCUMENT FOR HACKATHON DEMO --`.
- [x] **T2.8** `[M]` `generator/documents.py`: render promise and status events into documents; write `_truth/doc_labels.jsonl` (per doc: list of `{item_id, stage, promised_date, date_resolution, quote}`). The quote in the label must be an exact substring of the rendered text (assert).
- [x] **T2.9** `[A]` `generator/catalog.py`:
  - action offers (EXPEDITE, AIR_FREIGHT, ALT_SOURCE with alt vendor + its own history rows, RESEQUENCE edge changes, TEMP_POWER), each with a rendered source document;
  - `catalog/bids.json` for one not-yet-awarded package (3–4 bids).
- [x] **T2.10** `[A]` `generator/events.py`:
  - the time-ordered `events/stream.jsonl` from `as_of` for 8–12 weeks: `{event_id, ts, kind: DOC_ARRIVED|STAGE_COMPLETED|TOOL_FAILURE|DOC_MISSING, payload}`;
  - **plant** one dramatic event for the demo: a power transformer slip plus a second item from the same factory slipping within 10 days.
- [x] **T2.11** `generator/world.py` + CLI `ers generate --seed S --out DIR` writes the full folder plus `manifest.json` (all parameters, benchmark file hash, generator version). **The same seed gives a byte-identical output.**
- [x] **T2.12** `[M]` `docs/DATASET.md`: how the data is built, what's synthetic, the benchmark table with sources, the truth/visible split, known simplifications.

**Tests:**
- determinism (same seed → same hashes);
- every vendor name ends `(synthetic)`;
- no model-number regex hits;
- every label quote is a substring of its document;
- history rows ≥ 300 for each major category at the default size.

---

## 6. Phase 3: Specialists

Each specialist exposes **service functions** decorated with `@audited` that take schema objects and return `Envelope[...]`. Formulas are in **MD §7.x**; implement them exactly.

### 6.1 S1 Extractor `[P]` (MD §7.1)
- [x] **T3.1.1** `prepass.py`:
  - normalize text while keeping an offset map;
  - regexes for tags `\b[A-Z]{2,4}-[A-Z]-\d{2}\b`, `PO-\d{3,6}`, PO line `line \d+`;
  - date candidates via `dateparser.search.search_dates` with `RELATIVE_BASE=received_at`.
- [x] **T3.1.2** `llm.py`: Claude structured extraction with the Anthropic Python SDK:
  ```python
  import anthropic
  from ers.schema.evidence import LLMExtractionBatch   # Pydantic: list of {quote, stage, date_text, resolved_date, date_resolution, item_ref_text, flags}
  client = anthropic.Anthropic()                       # reads ANTHROPIC_API_KEY
  resp = client.messages.parse(
      model=settings.llm_model,                        # default "claude-opus-5-5" from ERS_LLM_MODEL
      max_tokens=16000,
      system=EXTRACTION_SYSTEM_PROMPT,                 # rules from MD §7.1 step 2, as a constant (prompt-cacheable)
      messages=[{"role": "user", "content": render_user_prompt(doc, registry_summary, prepass_hits)}],
      output_format=LLMExtractionBatch,
  )
  if resp.stop_reason == "refusal": ...                # treat as extraction failure for this doc
  batch = resp.parsed_output                           # validated Pydantic object
  usage = resp.usage                                   # input_tokens / output_tokens → LLMUsage + cost
  ```
  - Keep the system prompt constant so it is cacheable. Put the registry summary (tags, descriptions, vendor names) in the user message.
  - Enable server-side refusal fallbacks per the current Anthropic docs if available for the chosen model.
  - Cost estimate uses the prices in `config/settings.yaml` (`llm.prices`: Opus 5.5 $4/$20 per MTok in/out; Haiku 5.5 $0.10/$0.50).
- [x] **T3.1.3** `verify.py`: `verify_quote(doc_text, quote) -> span | None` (exact after whitespace normalization; else rapidfuzz `partial_ratio ≥ 98` with alignment). Unverified → `RejectedExtraction(reason="UNVERIFIED_QUOTE")`. Also implement the date sanity checks.
- [x] **T3.1.4** `link.py`: scoring per MD §7.1 step 5; `LinkResult` with candidates, method list, `link_confidence = clip(top1 * (top1 - top2) / 0.15, 0, 1)` capped at `top1`; `AMBIGUOUS_LINK` if `top1 < 0.6` or margin `< 0.15`.
- [x] **T3.1.5** `conflicts.py`: same (item, stage), different docs within 7 days, |Δdate| > 7 days → `CONFLICT` on both.
- [x] **T3.1.6** `service.py`:
  - `extract_promises(documents, registry, thread_context=None) -> Envelope[ExtractionResult]`;
  - `link_reference(text, registry) -> Envelope[LinkResult]`;
  - confidence per MD §7.1;
  - review tasks created;
  - API failure → mark `EXTRACTION_FAILED`, continue.
- [x] **T3.1.7** Offline test double: `FakeLLM` that returns labels from fixtures, so unit tests never call the API. One integration test, marked `@pytest.mark.live`, calls the real API on 3 docs.

**Tests:**
- quote verifier (exact, whitespace variance, fuzzy, rejection);
- linker (exact tag, PO line, fuzzy description, ambiguity);
- conflict detection;
- confidence arithmetic;
- the "unverified quotes reach output = 0" property over the fixtures.

### 6.2 S2 Forecaster `[A]` (MD §7.2)
- [x] **T3.2.1** `features.py`: build the design matrix (one-hot category, custom bool, ordinal voltage and rating, log quantity, order quarter), plus manufacturer ids.
- [x] **T3.2.2** `model.py`: per stage, ridge log-linear regression (sklearn `Ridge`) + empirical-Bayes manufacturer effect (shrink mean residual by `n_m/(n_m + σ²/τ²)`; estimate τ² by method of moments, floored at 1e-4) + residual σ per category.
- [x] **T3.2.3** `conformal.py`:
  - split by **project** (60/20/20);
  - normalized residuals `r = (log y − μ̂)/σ̂`;
  - per-category (Mondrian) when ≥ 30 rows, else pooled;
  - for each level in `[0.5, 0.8, 0.9]`, lower/upper order statistics with the `⌈(n+1)·q⌉/n` correction;
  - produce calibrated quantiles p05…p95 (p05/p95 from level 0.9, p10/p90 from 0.8, p25/p75 from 0.5, p50 = μ̂ adjusted by the median residual);
  - sort to prevent crossing;
  - fill `CalibrationInfo` with coverage on the calibration fold.
- [x] **T3.2.4** `truncation.py`: in-progress stage → remaining-duration `Dist` via `truncate_below(elapsed)`.
- [x] **T3.2.5** `orderby.py`: Monte Carlo sum of the stage chain (N = 20k, seed) → `Q_chain(α)` → `order_by = roj − Q`.
- [x] **T3.2.6** `drivers.py`: multiplicative effects `exp(β_k x_k)`, the manufacturer effect with its n, and the baseline with a benchmark provenance.
- [x] **T3.2.7** `service.py`: `fit_forecaster(history_ref) -> Envelope[FitReport]`, `forecast_lead_time(item, as_of, stage_status=None)`, `order_by_date(item, roj_date, confidence_level=0.9)`, `explain_forecast(item)`. Confidence per MD §7.2. Models are persisted to `state/models/forecaster_<hash>.json` (coefficients only; no pickle).

**Tests:**
- recovers known coefficients on simulated data;
- conformal coverage on a synthetic exchangeable set is within ±3 pp;
- quantiles monotone;
- OOD category → `needs_human`;
- order-by date decreases as α increases.

### 6.3 S3 Reliability `[A]` (MD §7.3)
- [x] **T3.3.1** `posterior.py`:
  - NIG regression through the origin on `z = e/sqrt(h)`, `x = sqrt(h)`, with weights `w = 1/(#promises per item)`;
  - functions `prior_from_category(rows) -> (m0, κ0, a0, b0)` (empirical Bayes: m0 = weighted mean bias across vendors in the category), `update(prior, rows) -> Posterior(Λn, mn, an, bn)`, `bias_posterior(post) -> scipy.stats.t`, `predictive_slip(post, h) -> scipy.stats.t` with `df = 2an`, `loc = h·mn`, `scale = sqrt((bn/an)·h·(1 + h/Λn))`.
- [x] **T3.3.2** `integrity.py`: `PIS = P(|b| ≤ tol)` from the Student-t posterior; labels per MD §7.3; templated summary sentence.
- [x] **T3.3.3** `momentum.py`: revisions Δ normalized by sqrt(gap); mean + t-stat; lag-1 autocorrelation; `P(slip | last slip)` with a Beta(1,1) prior.
- [x] **T3.3.4** `fuse.py`: `fuse(inside: Dist, outside: Dist) -> (Dist, z)` by quantile averaging with weight `w = Var_out/(Var_in + Var_out)`; `z = |med_in − med_out|/sqrt(Var_in + Var_out)`; flags at 2 and 3.
- [x] **T3.3.5** `service.py`: `score_vendor`, `adjust_promise` (DateDistribution anchored at `as_of`, truncated below 0 for future milestones), `fuse_belief`, `update_with_actual` (idempotent on `promise_event_id`; persists the posterior in state). Confidence per MD §7.3.

**Tests:**
- the posterior matches a brute-force 2-D grid posterior on a toy dataset (tolerance 1e-2);
- with ≥ 8 obs, bias recovery r ≥ 0.8 on generated vendors;
- the padder gets label PADDED, the strong optimist OPTIMISTIC;
- fusion weights favour the tighter view;
- z > 3 → needs_human.

### 6.4 S4 Simulator `[A]` (MD §7.4)
- [x] **T3.4.1** `graph.py`:
  - build a DAG from `ItemBelief`s and `Activity`s: item remaining stages as nodes in order; `ON_SITE` → install activity; install → commissioning chain → `ENERGIZATION`; `earliest_start` constraints; `EXTERNAL` utility node;
  - validate acyclic; compute the topological order once; integer node indices;
  - support edge overrides (RESEQUENCE) and bypasses (TEMP_POWER).
- [x] **T3.4.2** `copula.py`: `sample_uniforms(n_scen, nodes, factor_loadings, rng) -> U[n_scen, n_nodes]` using `Z = G·Λᵀ + sqrt(1 − rowsum(Λ²))·ε`; assert rowsum(Λ²) < 1; `independent=True` → ε only.
- [x] **T3.4.3** `engine.py`:
  - `durations = ppf_j(U[:, j])` per node (vectorized per node);
  - forward pass in topological order: `start = max(earliest, max(finish[preds]))`, `finish = start + d`;
  - return finish times `[n_scen, n_nodes]` (float32) and argmax-predecessor indices for critical-path tracing;
  - completed stages are fixed points; committed actions are applied via `planner/effects.py`.
- [x] **T3.4.4** `metrics.py`:
  - P(on time), quantile dates, E[delay], E[L], MCSE, VaR90/CVaR90;
  - criticality index (trace back from ENERGIZATION along the argmax preds; item i is critical if any of its nodes is on the traced path);
  - cruciality (Spearman via rank transform; vectorized);
  - `p_late_vs_roj`.
- [x] **T3.4.5** `shapley.py`:
  - common-random-numbers permutation Shapley;
  - players = items; `v(S) = E[L] − E[L(X^S)]`, where X^S has S's remaining durations set to plan;
  - "plan" = `StageRecord.planned_finish`-derived durations, or the latest promise point when no plan exists;
  - antithetic permutations; returns φ and a 95% CI per item;
  - `exact_shapley(...)` by enumeration for n ≤ 8 (test oracle);
  - efficiency check.
- [x] **T3.4.6** `service.py`: `simulate_energization`, `attribute_risk`, `compare_correlation`, `what_if(overrides)`. Confidence per MD §7.4. Rationale template for the top-3 risk owners.

**Tests:**
- a deterministic toy graph gives a known T_E;
- independent vs copula: same marginals (KS test p > 0.01 per node), wider P90 for the copula on a shared-factor case;
- exact vs permutation Shapley within CI for n = 6;
- Σφ = v(N) within 1%;
- **CI-vs-Shapley counterexample**: a 1-day critical item gets CI ≈ 1 but φ ≈ 0;
- performance: N = 10k with 400 nodes < 2 s on a dev laptop (mark `@pytest.mark.perf`).

### 6.5 S5 Planner `[A]` (MD §7.5)
- [x] **T3.5.1** `effects.py`: apply an action set to the per-scenario duration matrix (EXPEDITE with Bernoulli success per scenario, AIR_FREIGHT replace, ALT_SOURCE replace the chain, RESEQUENCE edge edits, TEMP_POWER bypass + daily cost). Validate that the action is in the catalog (rule 5).
- [x] **T3.5.2** `greedy.py`: MD §7.5.3 stage A, with common random numbers, budget, exclusive groups; return the ordered actions with marginal gains.
- [x] **T3.5.3** `milp.py`:
  - build sparse matrices for the MD §7.5.3 stage B formulation;
  - solve with `scipy.optimize.milp` (integrality for `y`, continuous `t`, `u`; bounds; `options={"time_limit": cfg}`);
  - handle RESEQUENCE/TEMP_POWER by enumeration over ≤ 4 variants;
  - return the chosen action ids and solver status.
- [x] **T3.5.4** `evaluate.py`: out-of-sample evaluation on fresh scenarios (new seed); paired comparison → `p_beats_runner_up`; `expected_cost_after`, `p_on_time_after`.
- [x] **T3.5.5** `evoi.py`: MD §7.5.4 with R = 16 simulated answers, greedy re-optimization, restricted to the top-k items by φ plus open-action items; returns `ChaseItem`s with EVOI and CI; templated `question` and `why`.
- [x] **T3.5.6** `approvals.py`: create `PENDING_APPROVAL` records; `approve_action(approval_id, approver, decision, idempotency_key)`; COMMITTED actions are written to state; repeats are no-ops.
- [x] **T3.5.7** `service.py`: `recommend_recovery`, `plan_chases`, `evaluate_plan`, `approve_action`. Confidence per MD §7.5. Templated rationales citing the action's source document.

**Tests:**
- greedy picks the obviously best single action on a toy case;
- the MILP finds the "two parallel paths" combo that greedy misses (constructed case);
- budget respected; exclusive groups respected;
- out-of-sample cost ≥ in-sample (optimizer's curse visible);
- EVOI ≈ 0 for an item with large slack, and > 0 for a decision-flipping item;
- double approval → one commit.

### 6.6 S6 Award `[A]` maths, `[P]` wiring (MD §7.6)
- [x] **T3.6.1** `service.py`: `risk_adjusted_award(package, bids, project, beliefs, activities, risk_aversion=0.0)` using S3 adjust → S2 forecast → S3 fuse → S4 simulate, with common random numbers across bids; TRC; P(best) from paired fresh scenarios; templated reasons with the price delta, reliability evidence and expected-cost delta, each cited.

**Tests:** a cheap but unreliable vendor loses to a pricier reliable one when the delay cost is high; it wins when the delay cost is ~0.

---

## 7. Phase 4: Pipeline, replay, state (D3–D4) `[P]`

- [x] **T4.1** `pipeline/beliefs.py`: build `ItemBelief`s per item. Completed stages from actuals; the current/next promised milestone via S3 adjust + S2 outside view + fuse; the remaining stages from S2; correlation loadings from vendor factory / category commodity / logistics region.
- [x] **T4.2** `pipeline/run.py`: `run_pipeline(project_id, new_documents=None) -> Envelope[PipelineResult]`, running S1 on the new docs → persist events/review tasks → S3 updates for resolved promises → beliefs → S4 → S5 (plan + chases) → persist the run (deterministic `run_id` from the inputs hash + seed).
- [x] **T4.3** `pipeline/replay.py`: `ers replay --project P [--until DATE] [--step day]` processes `events/stream.jsonl` in order, using `once(event_id)` for idempotency. It checkpoints after each event; after each simulated day it calls `run_pipeline`. A `TOOL_FAILURE` event makes S1 raise for that doc → it is logged, retried on the next run, and the pipeline continues.
- [x] **T4.4** Resilience test (E8): run the replay, kill it at a random event (subprocess), restart, and compare the final state hash with an uninterrupted run (same seed). There must be zero duplicate approvals or commits.

---

## 8. Phase 5: MCP servers (D3–D5) `[P]`

- [x] **T5.1** `mcp_servers/base.py`: helper `make_server(name, tools)` using the official MCP Python SDK (`from mcp.server.fastmcp import FastMCP`). Each tool function:
  - takes schema-typed args (or `project_id` for suite tools);
  - calls the service;
  - returns `Envelope.model_dump(mode="json")`.
  - On an exception it returns an `Envelope` with `needs_human=True` and a warning; it never crashes.
  - Verify the API names against the installed `mcp` package docs before coding.
- [x] **T5.2** One server per specialist: `ers-extractor`, `ers-forecaster`, `ers-reliability`, `ers-simulator`, `ers-planner`, `ers-award`. Tools as listed in MD §7.x. **Every tool accepts inline objects**, so it works without our DB.
- [x] **T5.3** `ers-suite`: all tools + `run_pipeline(project_id, new_documents?)`, `get_project_status(project_id)`, `list_review_tasks(project_id)`, `resolve_review_task(task_id, resolution)`, `approve_action(approval_id, approver, decision, idempotency_key)`.
- [x] **T5.4** Tool descriptions (docstrings) written for an agent reader: *when to use it*, inputs, outputs, and "outputs include `confidence`, `needs_human`, `provenance`; if `needs_human` is true, ask a person before acting."
- [x] **T5.5** CLI `ers mcp <server> --transport stdio|http --port N`. `.mcp.json.example` for Claude Code, plus a Claude Desktop config snippet in the README.
- [x] **T5.6** Smoke test with the MCP Python client: list the tools and call each with fixtures.
- [ ] **T5.7** **Amber demo** (D5): connect Claude Desktop/Code to `ers-suite` and run the three prompts in MD §12. Record the screen for the video.

---

## 9. Phase 6: API and dashboard (D2–D5) `[P]` API, `[M]` UI

- [x] **T6.1** `[P]` FastAPI `ers/api/app.py` with CORS for localhost:5173. Endpoints:
  - `GET /projects`, `GET /projects/{id}/status`, `GET /projects/{id}/risk?mode=copula|independent&as_of=`;
  - `GET /projects/{id}/items/{item_id}` (belief, stages, promise history, evidence);
  - `GET /projects/{id}/vendors`;
  - `GET /projects/{id}/plan`, `POST /approvals/{approval_id}` (body: approver, decision, idempotency_key);
  - `GET /projects/{id}/chases`, `GET /projects/{id}/award`;
  - `GET /projects/{id}/review-tasks`, `POST /review-tasks/{id}/resolve`;
  - `GET /projects/{id}/audit?limit=`;
  - `GET /documents/{doc_id}` (text + highlights);
  - `GET /projects/{id}/timeline` (risk snapshots per simulated day, for the slider).
- [x] **T6.2** `[M]` Generate TS types from `schemas/*.json`. Build every page **against fixture JSON first** (`web/src/fixtures/`, produced by `ers pipeline --dump-fixtures`), then swap in the API with TanStack Query.
- [x] **T6.3** `[M]` Pages (MD §11), in cut-line order: 1 Energization → 3 Item → 2 Risk owners → 4 Vendors → 5 Recovery → 8 Review & Audit → 6 Chase → 7 Award. Components:
  - `ProbabilityHeader`;
  - `EnergizationHistogram` (target line, P50/P80 markers);
  - `ShapleyVsCriticalityBars`;
  - `StageGanttWithBands`;
  - `PromiseDriftChart` (x = stated_at, y = promised_date, plus the fused P10–P90 band);
  - `EvidenceViewer` (highlight the quote span);
  - `VendorCard`;
  - `PlanTable` + `ApproveButton`;
  - `ChaseList`;
  - `AwardTable`;
  - `AuditTable`;
  - `ProvenancePopover` (on every number);
  - `TimelineSlider`.
- [x] **T6.4** `[M]` Visual QA at 1920×1080: readable fonts in a screen recording, one accent colour for risk, ranges shown everywhere.

---

## 10. Phase 7: Evaluations (D5–D6) `[A]` E1–E5, `[P]` E6–E8

Implement in `ers/eval/` (the only place allowed `allow_truth=True`). Each eval writes `reports/<eval>/{summary.json, *.png, table.md}`. Held-out seeds: `10000–10049`. Definitions and pass bars: **MD §10**.

- [x] **T7.1** E1 calibration: interval coverage at 50/80/90 plus a PIT histogram for (a) point promise, (b) uncalibrated, (c) conformal; plus energization P80 coverage across projects.
- [x] **T7.2** E2 bias recovery: scatter of true vs posterior bias; label confusion matrix; error vs n_obs curve; the misspecified-vendor subset.
- [x] **T7.3** E3 decision quality: realized cost on the true future for B0/B1/B2/greedy/MILP at the same budget; mean, median, P90; bar chart.
- [x] **T7.4** E4 Shapley: exact vs estimator; efficiency; the CI-vs-Shapley example figure.
- [x] **T7.5** E5 EVOI: realized cost after answers under a call budget, for EVOI vs all-late vs random.
- [x] **T7.6** E6 extraction: precision, recall, date accuracy by resolution type, link accuracy, unverified-quote rate (must be 0), review rate.
- [x] **T7.7** E7 performance and cost: p50/p95 latency per tool; tokens and $ per doc and per pipeline run → `reports/e7/table.md` (copied into the README).
- [x] **T7.8** E8 resilience (T4.4 harness).
- [x] **T7.9** `ers eval all` runs everything and writes `reports/final/` for the README and deck.

---

## 11. Phase 8: Docs, README, demo assets (D5–D7) `[P]` README, `[M]` deck/video

- [x] **T8.1** README per MD §16.3, including:
  - the **models, cost and latency table** (from E7);
  - the **rule-compliance checklist** (MD §2.3–2.4);
  - **assumptions and limitations**.
- [x] **T8.2** `docs/ARCHITECTURE.md`: the diagram from MD §5.2 and the data flow from MD §5.3.
- [x] **T8.3** `ers demo --seed 42`:
  - generate a fresh world (no cache);
  - fit S2/S3 on its history;
  - run the pipeline;
  - start the API;
  - print the URLs and the MCP connect command.
- [x] **T8.4** `[M]` Deck (10 slides, MD §16.2) using the eval plots from `reports/final/`.
  - 1 Dec: draft deck made (kept outside the repo); fill in colleges; verify the slide-2 sources before presenting.
  - 2 Dec: deck all one dark theme; colleges filled (IIT Madras); slide-2 delay cost re-sourced to STL Partners + Marsh; lead-time quotes human-checked.
- [ ] **T8.5** `[M]` Video (≤ 5:00, MD §16.1 storyboard): record on D7 morning; keep a backup take.
- [ ] **T8.6** Fresh-clone test on a second machine: clone → `uv sync` → `.env` → `uv run ers demo` → works within 10 minutes.
  - 1 Dec: fresh clone on the build laptop passes (clone + `uv sync` + `ers demo --no-serve` 69 s with a warm uv cache; `npm install` 22 s, `npm run build` OK). Still to do on a second machine.

---

## 12. Integration checkpoints (do not skip)

| When | Gate | Command / check |
|---|---|---|
| D1 12:00 | Schema frozen | `ers schema export` committed; [A]+[P] approve |
| D1 21:00 | World exists | `ers generate --seed 42` → full folder, tests pass |
| D2 21:00 | S1–S3 envelopes | Unit tests pass; S1 on 10 docs (fake LLM) |
| **D3 21:00** | **Vertical slice** | `ers pipeline --project proj_42` → `EnergizationRisk` → dashboard page 1 shows real P(on time) |
| D4 21:00 | Act loop | Plan → approve → re-simulate changes the numbers; replay resumes after a kill |
| D5 23:59 | **Feature freeze** | MCP suite works in Claude Desktop/Code; all pages render |
| D6 20:00 | Dress rehearsal | Full demo run-through; `ers eval all` complete; README final |
| D7 | Submit | ≥ 4 h before the deadline; video uploaded; links tested |

**Cut line** (MD §14.4): if a gate slips, cut from the *Could* / *Stretch* lists first, never the evals E1/E2/E3/E6.

---

## 13. Pre-submission checklist

- [ ] `uv run pytest -q` green; `ruff` clean.
- [ ] Fresh clone → demo works (T8.6).
- [ ] No `.env`, keys or `_truth` data from other seeds in the repo; `git grep -i "api_key"` shows only `.env.example`.
- [ ] Every vendor name in the demo ends with `(synthetic)`; no model numbers (`ers lint-data`).
- [x] Every benchmark number has a URL + quote + `verified_by`, or `assumption: true`.
- [ ] README: setup, MCP config, models/cost/latency table, eval results, compliance checklist, assumptions.
- [ ] Video ≤ 5:00, shows an end-to-end realistic example, hand-offs visible, the Amber/MCP moment, proof plots.
- [ ] Deck 8–10 slides.
- [ ] Devpost form: track + challenge, Student division, repo link, video link, deck, names + colleges.

---

## 14. Kick-off prompts for each owner's coding agent

**Antareep's agent:**
> Read `plan.md` §0 and `docs/01_MASTER_DOCUMENT.md` §5, §6, §7.2–§7.6 and §8. Start with T1.4 (`ers/common/dist.py`), writing tests first. Then T2.2, T2.3, T2.5, T2.6, T2.9, T2.10, then T3.3.x (S3), T3.2.x (S2), T3.4.x (S4), T3.5.x (S5), T3.6.1. Implement formulas exactly as written in the MD. After each task, run `uv run ruff check . && uv run pytest -q` and stop for review.

**Preeti's agent:**
> Read `plan.md` §0 and `docs/01_MASTER_DOCUMENT.md` §5, §6, §7.1, §8 and §12. Do Phase 0 (T0.1–T0.6), then T1.1–T1.3 and T1.5–T1.9 (schema to be co-reviewed by Antareep by 12:00 D1), then S1 (T3.1.x) with a FakeLLM for tests, then Phase 4 (pipeline/replay), Phase 5 (MCP) and T6.1 (API). After each task, run the checks and stop for review.

**Muskan's agent:**
> Read `plan.md` §0 and `docs/01_MASTER_DOCUMENT.md` §9 and §11. Do T0.7 (web scaffold), T2.1 (benchmarks: I will verify the sources myself), T2.4, T2.7, T2.8, T2.12, then T6.2–T6.4 (dashboard against fixtures first), then T8.4–T8.5 support. Use synthetic names only. Every number on screen needs a provenance popover.
