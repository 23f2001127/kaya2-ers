# FirstPower: Energization Risk Suite (ERS) Master Document

**Kaya AI Grand Challenge, Edition 2 ("The Dawn of Superintelligence")**
Track 03, Vertical Agents · Students division · Team: Antareep, Preeti, Muskan
Round 1 window: 30 Nov – 6 Dec 2026 · Submission deadline: **Sunday 6 Dec 2026** (check the exact time and time zone on Devpost on Day 1)

> **Status: FROZEN, 29 Nov 2026.** This document is the single source of truth for the project. If code and this document disagree, one of them is wrong; fix it and record the change in §19 (Decision log). The working name "Energization Risk Suite (ERS)" is a placeholder and will be replaced before submission.

**Companion documents**
- `docs/02_PLAIN_LANGUAGE_GUIDE.md`: everything here in plain language, with examples. Read it first if a section here feels dense.
- `plan.md` (repo root): the task-by-task build plan for coding agents (Claude Code).

---

## Table of contents

1. [One-page summary](#1-one-page-summary)
2. [The hackathon: rules and how we satisfy each one](#2-the-hackathon-rules-and-how-we-satisfy-each-one)
3. [Understanding Kaya's business](#3-understanding-kayas-business)
4. [The problem we solve](#4-the-problem-we-solve)
5. [Solution overview](#5-solution-overview)
6. [Shared data format](#6-shared-data-format)
7. [The six specialists in detail](#7-the-six-specialists-in-detail)
8. [Cross-cutting rules](#8-cross-cutting-rules)
9. [Data: synthetic generator and public benchmarks](#9-data-synthetic-generator-and-public-benchmarks)
10. [Evaluation plan](#10-evaluation-plan)
11. [Dashboard](#11-dashboard)
12. [Amber integration via MCP](#12-amber-integration-via-mcp)
13. [Tech stack and repository layout](#13-tech-stack-and-repository-layout)
14. [Implementation plan and timeline](#14-implementation-plan-and-timeline)
15. [Team: roles and detailed guidelines](#15-team-roles-and-detailed-guidelines)
16. [Demo video, pitch deck, README](#16-demo-video-pitch-deck-readme)
17. [Risks and mitigations](#17-risks-and-mitigations)
18. [Research references](#18-research-references)
19. [Decision log and open questions](#19-decision-log-and-open-questions)
20. [Appendix A: glossary](#appendix-a-glossary)
21. [Appendix B: notation](#appendix-b-notation)

---

## 1. One-page summary

**The one-line pitch.** *Kaya already hears every vendor promise. ERS tells Amber which promises to believe, what each risk costs, and what to do next.*

**Context.** On a hyperscale data center, the day the building gets permanent power (the **energization date**) is when the owner starts earning. Published estimates put the cost of a day's delay at roughly $0.5M to more than $1M, and reported tenant penalty demands run higher (§4.3). That date is controlled by a few dozen **long-lead** power and cooling items: switchgear, transformers, generators, UPS, chillers. Their lead times run to months, and for power transformers to more than two years. Kaya's product already tracks these items, chases vendors by phone and email, and flags late deliveries 2–4 weeks earlier than manual tracking.

**The gap.** Today's tools, Kaya's included, report what vendors *say*. None of them:
1. says how far to **believe** each vendor's promised date, given that vendor's track record;
2. turns all the item-level uncertainty into a **calibrated probability of hitting the energization date** and an expected cost of delay in dollars;
3. says **which items actually own that risk**, in dollars that add up;
4. says **which vendor to call next**, ranked by how much the answer could change a decision;
5. says **which recovery actions to buy** (expedite, air freight, alternate source, resequence) within a budget.

**Our solution.** A suite of **six specialist agents**, each its own MCP server, sharing one probabilistic data format:

| # | Specialist | What it does | Track 03 list |
|---|---|---|---|
| S1 | **Evidence Extractor** | Turns vendor emails and call transcripts into structured *promise events*, each with a verified quote and linked to the right PO line and item | supports all |
| S2 | **Lead-Time Forecaster** | Gives calibrated delivery ranges per item and stage, says what drives them, and computes probabilistic order-by dates | ✔ Lead time prediction |
| S3 | **Promise Reliability Scorer** | Learns each vendor's habitual slip, gives a *Promise Integrity Score*, and converts a promise into a realistic date distribution | new (answers "is this vendor safe to trust?") |
| S4 | **Energization Risk Simulator** | Monte Carlo over the project dependency graph with correlated shocks. Gives P(on time), P50/P80 dates, expected delay cost, and a Shapley split of the risk across items | ✔ Schedule & delivery risk |
| S5 | **Recovery & Chase Planner** | Chooses recovery actions within a budget by optimizing over sampled scenarios, and ranks vendor calls by *expected value of information* | new |
| S6 | **Risk-Adjusted Award** | Picks between bids using price plus expected cost of delay | extends bid leveling |

**Why it wins:**
1. **Mathematical core.** One formal objective drives everything; the last edition's winner had a mathematical formulation.
2. **Novel combination.** We combine ideas that are rarely joined: forecast-evolution theory applied to vendor promises, value of information, Shapley attribution, copula-correlated Monte Carlo, conformal calibration, and scenario-based optimization.
3. **Exact fit to Kaya.** It sits on top of Kaya's own data stream: the promises its voice agent collects.
4. **Evidence over claims.** Calibration plots, bias recovery, decision cost against baselines, and zero fabricated quotes.

---

## 2. The hackathon: rules and how we satisfy each one

### 2.1 Event facts
- Organizer: Kaya AI. Edition 2 of their India hackathon. Prize: $1,500 per division, plus The Chainsmokers live in Mumbai on 18 Dec 2026.
- Teams of 2–4. We are 3, in the **Students** division.
- Round 1: 30 Nov – 6 Dec 2026. The top 10 go to Round 2 (agents taken further) and a live demo at the Mumbai finale.
- No published judging criteria. We infer them from the brief's "What we're looking for", "What every specialist must do" and "Go deeper than an API call" sections.
- Mentors from Kaya hold office hours during Round 1. **Use them**: see §19 for the questions to ask.

### 2.2 What we submit (by 6 Dec)
1. Track and challenge: *Track 03, Vertical Agents: a suite of specialist agents for long-lead equipment risk*. Division: Student.
2. Code repository link, with a README covering setup and how to run.
3. Demo video, **at most 5 minutes**, solving a realistic example end to end.
4. Pitch deck, **8–10 slides**.
5. Names and affiliations (college) of all three members.

### 2.3 Track 03 rules → how we comply

| # | Rule (brief wording, shortened) | How ERS complies | Owner |
|---|---|---|---|
| T1 | "Build a suite of specialist agents procurement teams would actually use… as complete as you can make it, every specialist… world class" | Six specialists covering the lifecycle from award to energization (§5). The deck has a workflow-coverage map. Depth is proven with evaluations (§10). | All |
| T2 | "Specialists should work together as one product, each agent's output feeding the next" | S1 → S3 → S2 → S4 → S5/S6, all through the shared format (§6). | Preeti, Antareep |
| T3 | "Add specialists we haven't listed" | S3 (Promise Reliability) and S5 (Recovery & Chase) are new. | Antareep |
| T4 | "Callable by another agent (MCP/API) and work on its own" | One MCP server per specialist plus a combined suite server. Every tool accepts **inline inputs**, so each works without our database and without the other specialists (§7, §12). | Preeti |
| T5 | "Structured input, structured output" | Pydantic models → JSON Schema. Every tool returns the standard `Envelope` (§6.2). | Preeti |
| T6 | "Show its sources for every answer: document, page, row, website" | Every number carries `provenance`, enforced by a validator (§8.1). | All |
| T7 | "Confidence score; hand the decision to a person when not sure" | Each specialist computes confidence from measurable quantities, never from an LLM's self-report, and sets `needs_human` against thresholds in config (§8.2). | All |
| T8 | "Never make things up: invented vendors, products, model numbers, sources" | Synthetic entities are labelled `(synthetic)`. Specs are generic, with no model numbers. Benchmarks are real and cited. The extractor rejects any quote that isn't in the source. The optimizer proposes only catalog actions (§8.3). | All |
| T9 | "No built-in answers; works on new inputs" | A parameterized generator builds fresh projects. No cached outputs and no demo caches. The demo runs live (§8.4, §9). | Antareep, Preeti |
| T10 | "README, simple setup, models named, rough cost and response time per run" | `uv sync` plus one command. The README has a model, cost and latency table, measured by eval E7 (§10). | Preeti |
| T11 | "Shared data formats across the suite" | §6. | Preeti, Antareep |
| T12 | Data: "public sources and sample data you create… cite… explain how you built any dataset" | `data/benchmarks/*.yaml` with URLs, plus `docs/DATASET.md` generated from the generator manifest (§9). | Muskan, Antareep |
| T13 | Looking for: "right on problems they haven't seen, every finding traced" | Held-out generated projects; provenance everywhere. | All |
| T14 | Looking for: "hand off cleanly, more than the sum of parts" | The demo shows each hand-off on screen (§16). | All |
| T15 | Looking for: "something a procurement manager would use tomorrow" | The output is an action list: whom to call today, what to approve, what each choice costs. | All |

### 2.4 General rules (every track) → compliance

| # | Rule | Compliance |
|---|---|---|
| G1 | Structured output (JSON) | `Envelope` on every tool |
| G2 | **Run as an MCP server** so Amber can connect directly | Per-specialist servers plus a suite server. stdio and Streamable HTTP transports. |
| G3 | Sources for every answer, including photo and recording | Provenance with document, line, character span, recording timestamp, URL, dataset row |
| G4 | Confidence score + human hand-off | §8.2 |
| G5 | No invented vendors, products, model numbers, sources | §8.3 |
| G6 | README with simple setup | §16.3 |
| G7 | Name the AI models used, with rough cost and response time per run | README table, measured by eval E7 |

### 2.5 "Go deeper than an API call": what we show

| Signal judges want | What we show |
|---|---|
| Long-running plans and memory; recover after a restart | A persistent state store. Vendor beliefs update across simulated weeks. The event replayer resumes after being killed; an idempotency key stops any action being committed twice. |
| Tool use with every step logged | Every MCP call is logged in the audit log, shown in the dashboard |
| Multimodal | *Stretch:* synthetic-voice vendor call recordings → speech-to-text → extractor, with timestamps as provenance |
| Document understanding | Emails, call transcripts, PO tables, schedule export, vendor letters |
| **Forecasting: honest ranges** | **The core of the product**: calibrated ranges with coverage proven by evaluation |
| **Linking records** | The extractor links free-text references ("the 3000A board for Hall B") to PO line, item tag and schedule activity |
| Research techniques | Ten or more papers applied (§18) |

---

## 3. Understanding Kaya's business

*Researched 27–29 Nov 2026 from Kaya's website, press and third-party coverage. Sources are in §18.4. Treat Kaya's performance numbers as company claims; they are not audited.*

### 3.1 Who they are
- Kaya AI: founded 2023, headquartered in Columbus, Ohio. CEO and co-founder **Ojonimi Bako**, an Ohio State industrial engineering alumnus. President and co-founder Nicholas Selz.
- $5.3M pre-seed (January 2025), led by 53 Stations, Suffolk Technologies and Soma Capital.
- CTO **Mukesh Jain**, who joined in December 2025 from Amazon, where he architected Rufus and built Amazon's Product Graph. The press release says Amber reads drawings, specs, submittals, RFIs, quotes and schedules and unifies them into a "project graph".
- Recognized in the BuiltWorlds AI Top 50, 2026. Claims SOC 2 compliance.
- Customers and partners named publicly: Suffolk, Turner (both with case studies), plus Haskell, ARCO Murray, Ferrovial and others.

### 3.2 What they sell (in their own words)
- Tagline: *"Plan, buy, and track long-lead equipment for data centers and infrastructure."*
- Data center page: *"Keep long-lead power and cooling equipment on schedule… Track switchgear, generators, transformers, and cooling equipment from procurement through delivery."*
- **Amber**: an "AI knowledge worker for construction". *"Ask Amber anything about your project. It flags risk before it becomes a delay."* *"She learns your vendors, your patterns."*
- **OFCI Command Center**: *"One live view of every owner-furnished item from PO to site."* Also: *"reduced time to compute risk means millions per day protected on the project schedule,"* and *"supplier intelligence, lead time benchmarks, and risk prediction all improve with every project."*
- **Voice Agent**: *"Kaya calls suppliers for updates so your team stops chasing."* Multi-language.
- **Supply Chain**: vendor, delivery and timeline tracking. *"Your team responds to exceptions, not noise."* Its illustration shows *"Eaton's lowest-cost option and ABB's fastest delivery surfaced side by side."*
- **Last Mile**: delivery calendar, project phone number, delivery confirmations.
- **Atlas**: equipment explorer in 3D. *"SLD analysis in 5 days… lead times and order-by dates."* *"Switchgear in 15 to 20 weeks"* against *"typical quote 52 to 80 weeks."* And: *"so long-lead items stop deciding your energization date."*
- Also: RFP editing, automated bid leveling, Smart Inbox, P&D log (procurement and delivery log), visual linking of submittals.
- Integrations: Procore, Autodesk ACC, Trimble, SAP, PeopleSoft. LLMs routed across OpenAI, Anthropic, Grok, Cohere.

### 3.3 What their results claim
- Turner: *"cut manual delivery follow-ups by 50%+ and flags delivery risks 2–4 weeks earlier."*
- Suffolk: P&D logs created ten times faster, about 80% less admin, scaled to more than 10 projects.
- The pattern: their wins are about **detection and coordination speed**.

### 3.4 What they appear to lack (our opening)
These are inferences from their public material. They may have internal work we can't see.

| Kaya has | Kaya does not show | ERS adds |
|---|---|---|
| A voice agent and Amber collecting vendor promises | Any model of *how far to believe* a promise | S3: Promise Integrity Score and promise-to-distribution conversion |
| Late-delivery flags 2–4 weeks early | Translation of a flag into energization impact in dollars | S4: P(on time), expected delay cost, Shapley risk ownership |
| "Risk prediction" (method unknown) | Calibrated ranges, and evidence that they're calibrated | S2: conformal-calibrated ranges plus a coverage evaluation |
| Atlas order-by dates (method unknown) | Order-by dates with an explicit confidence level | S2: `order_by_date(confidence=0.9)` |
| Cost-versus-speed bids side by side | A rule for choosing between them | S6: price plus expected delay cost |
| Chasing suppliers | Choosing *whom* to chase | S5: value-of-information call list |
| Flags | Recommended, budgeted fixes | S5: recovery optimizer with human approval |

### 3.5 How ERS fits into Kaya (the loop)
```
 Kaya Voice Agent / Smart Inbox ──► vendor emails, call transcripts
                │
                ▼
        S1 Evidence Extractor ──► promise events (quoted, linked)
                │
                ▼
        S3 Promise Reliability ──► "how much to believe" + adjusted dates
                │            ▲
                ▼            │  learns from every project (pooling)
        S2 Lead-Time Forecaster (reference class) ──► fused item beliefs
                │
                ▼
        S4 Energization Risk Simulator ──► P(on time), $ risk, risk owners
                │
                ▼
        S5 Recovery & Chase Planner ──► actions for approval + today's call list
                │                                      │
                ▼                                      ▼
        human approval (Amber UI)            back to the Voice Agent: whom to call
```
**Message to Kaya:** ERS does not replace anything they have. It is the decision layer on top of the data they already collect.

### 3.6 Signals to use in the pitch
- CEO with an industrial engineering background, and a CTO who built a product graph: **operations-research formulations run on a dependency graph** speak both of their languages.
- Selz: *"Project managers often miss the dependencies between fabrication, shipping and the submittal approval process."* That is our stage-chain model (§7.2).
- Selz: *"There's too much complexity and risk in construction to turn any project over to AI."* That is why ERS recommends and a human approves.

---

## 4. The problem we solve

### 4.1 Frozen problem statement
> On a hyperscale data center, the energization date is set by a few dozen long-lead power and cooling items. Their delivery dates are uncertain, correlated with each other, and reported by vendors whose promises are often optimistic. Today's tools, Kaya's included, track and chase these promises and flag lateness. Nothing turns the stream of promises into a **calibrated probability of hitting energization**, **prices each item's share of that risk**, says **which vendor to call next**, or says **which recovery action buys the most days per dollar**.

### 4.2 Primary user
- **The procurement or project controls lead** on a GC or owner team running a hyperscale data center build. They own the P&D log and report energization risk to the owner every week.
- **Caller:** Amber, Kaya's orchestrating agent, which calls our MCP tools.
- **Secondary users:** the project executive (approves spending), the superintendent (resequencing decisions), the estimator (award decisions).

### 4.3 Why it matters (numbers to cite; ranges, not single facts)
- Delay cost: estimates range from about $0.5M/day (vendor model for a 60–100 MW build) to "up to $1M per day" (Marsh). Reported tenant penalty demands have been quoted at $1M to more than $5M/day (press). **ERS takes delay cost per day as an input** and the demo uses a stated assumption.
- Lead times (Wood Mackenzie Q2 2025 survey, as reported by POWER magazine): switchgear about 44 weeks on average; power transformers about 128 weeks; generator step-up units 143–144 weeks. Kaya's own Atlas page: switchgear "typical quote 52 to 80 weeks". These must be verified at source before use (§9.4).
- Delays cascade: a late transformer blocks switchgear energization, which blocks UPS commissioning, which blocks integrated systems testing (IST), which blocks the hall going live.

### 4.4 How teams work today, and why it fails
1. A vendor says "ships March 3". The P&D log records **March 3**, a single date treated as fact.
2. The schedule uses that date. Risk is a red/amber/green flag set by judgment.
3. When the date slips, the team reacts: chase calls, escalation emails, expedite requests, usually for whichever item is *latest*, not the one that matters most.
4. Owners get "we're tracking 4 at-risk items", not "there's a 38% chance we miss energization, worth $X".

**Root causes:**
- Promises are treated as facts.
- Uncertainty is never combined across items.
- Correlation is ignored (two items from the same factory slip together).
- Attention goes to lateness, not to impact.
- Actions aren't compared by cost-effectiveness.

### 4.5 Scope
**In scope:** long-lead power and cooling equipment for one data center project (one or more halls), from bid award through delivery, installation and commissioning to the energization milestone.
**Out of scope:** bid scope leveling and exclusions (Kaya already has this), spec compliance, RFP drafting, vendor discovery, payments.

---

## 5. Solution overview

### 5.1 The one formulation behind everything
Let `X` be the random vector of all remaining stage durations for all items. Let `G` be the project dependency graph (stages → installation → commissioning → energization). Then:

```
T_E(X)   = energization date = longest-path finish time of node ENERGIZATION in G
L(T)     = c · max(0, T − D)                      # delay cost; c = $/day, D = target date
evidence = all promise events and actuals received up to "now"

Decision problem (solved by S5):
  minimize over A ⊆ Actions:   E_{X ~ p(X | evidence, A)} [ L(T_E(X)) ]  +  Σ_{a∈A} cost(a)
  subject to                   Σ_{a∈A} cost(a) ≤ B           (budget)
                               at most one action per (item, stage) group
                               irreversible or spending actions → human approval before commit
```
Each specialist provides one piece of this:
- **S1** turns raw text into `evidence`.
- **S2 and S3** build the belief `p(X | evidence)`: S2 is the outside view (reference class), S3 the inside view (this vendor's promise, adjusted for its track record).
- **S4** evaluates `E[L]`, P(on time), the quantiles, and how `E[L]` splits across items.
- **S5** chooses `A`, and chooses which questions to ask next (value of information).
- **S6** applies the same expectation to a different decision: which bid to award.

### 5.2 Architecture
```
                 ┌────────────────────────── MCP clients ──────────────────────────┐
                 │ Amber (simulated by Claude Desktop/Code)  ·  our dashboard API   │
                 └───────────────┬───────────────────────────────┬─────────────────┘
                                 │ MCP (stdio / Streamable HTTP)  │ REST (FastAPI)
      ┌──────────────────────────▼───────────────────────────────▼───────────────┐
      │  ers-suite MCP server (all tools + run_pipeline + approvals)              │
      │  ers-extractor · ers-forecaster · ers-reliability · ers-simulator ·       │
      │  ers-planner · ers-award   (one MCP server each, same Python core)        │
      └───────┬───────────────┬───────────────┬───────────────┬──────────────────┘
              │               │               │               │
       ┌──────▼─────┐  ┌──────▼─────┐  ┌──────▼─────┐  ┌──────▼─────┐
       │ specialists│  │  schema    │  │ state store│  │ audit log  │
       │ (pure Py)  │  │ (Pydantic) │  │ (SQLite)   │  │ (SQLite)   │
       └──────┬─────┘  └────────────┘  └────────────┘  └────────────┘
              │ LLM only in S1 (Claude via Anthropic SDK; optional local model)
       ┌──────▼──────────────────────────────────────────────────────────────┐
       │ data/: benchmarks (cited) · generated projects · history · docs     │
       │ data/generated/<id>/_truth/  ← hidden; ONLY the eval harness reads   │
       └─────────────────────────────────────────────────────────────────────┘
       web/ (React dashboard) ◄── FastAPI ── same specialist functions
```
**Design principle: one core, many front doors.** Every specialist is a plain Python package with pure functions (`input model → Envelope`). MCP servers, the FastAPI backend, the pipeline and the evals all call the same functions. No logic lives in the transport layers.

### 5.3 The pipeline, step by step
1. **Ingest**: new documents arrive (email, transcript, letter), or an actual event happens (shipped, delivered).
2. **S1 extract**: promise events with verified quotes, linked to items. Ambiguous ones go to the human review queue.
3. **S3 update**: each vendor's reliability posterior updates whenever a promise resolves (actual known). Every open promise becomes a date distribution.
4. **S2 forecast**: stage-duration distributions for not-yet-started stages. The outside view is fused with S3's inside view; disagreement is flagged.
5. **S4 simulate**: 10,000 correlated scenarios → energization distribution, expected delay cost, CVaR, criticality, Shapley risk ownership.
6. **S5 plan**: recovery actions within budget (proposed, needing approval), plus today's ranked call list.
7. **Human**: approves or rejects actions. Approved actions become commitments in state; the next run includes their effect.
8. **Audit**: every step is logged with inputs hash, outputs, sources and timing.

The pipeline is idempotent. Re-running it on the same state with the same seed gives the same result, and committed actions are never duplicated.

---

## 6. Shared data format

All schemas live in `ers/schema/` as Pydantic v2 models. JSON Schemas are exported to `schemas/*.json` for other agents. **The schema is frozen at noon on Day 1 (30 Nov).** Any later change needs both Antareep and Preeti to agree, plus a §19 entry.

Conventions:
- IDs are strings: `proj_…`, `item_…` (or the human tag, e.g. `SG-B-02`), `ven_…`, `doc_…`, `evt_…`, `act_…`.
- Dates are ISO `YYYY-MM-DD`. Durations are in **days** (float allowed). Money is in USD as float.
- Internally, time is days relative to `as_of`.

### 6.1 Core entities
```python
class Project(BaseModel):
    project_id: str
    name: str                       # e.g. "Synthetic Campus 7 (synthetic)"
    as_of: date                     # "now" for this run
    target_energization: date       # D
    delay_cost_per_day: float       # c, USD/day (an input assumption, cited in README)
    recovery_budget: float          # B, USD
    currency: str = "USD"
    halls: list[str]                # e.g. ["Hall-A", "Hall-B"]
    energization_scope: str         # e.g. "Hall-A permanent power + IST complete"

class Vendor(BaseModel):
    vendor_id: str
    display_name: str               # MUST end with "(synthetic)" for generated data
    categories: list[EquipmentCategory]
    factories: list[str]            # factory ids, for correlated shocks
    is_synthetic: bool = True

class EquipmentCategory(str, Enum):
    MV_SWITCHGEAR = "MV_SWITCHGEAR"; LV_SWITCHBOARD = "LV_SWITCHBOARD"
    POWER_TRANSFORMER = "POWER_TRANSFORMER"; UNIT_SUB_TRANSFORMER = "UNIT_SUB_TRANSFORMER"
    GENERATOR = "GENERATOR"; UPS = "UPS"; CHILLER = "CHILLER"; BUSWAY = "BUSWAY"; PDU = "PDU"

class Item(BaseModel):
    item_id: str                    # human tag, e.g. "SG-B-02"
    category: EquipmentCategory
    description: str                # generic spec, e.g. "480V 4000A switchboard"; NO model numbers
    attributes: dict[str, str | float | bool]   # voltage_class, rating, custom_design, quantity, hall
    vendor_id: str | None           # None if not yet awarded
    po_id: str | None
    po_line: str | None
    roj_date: date                  # required-on-jobsite date
    stages: list["StageRecord"]     # the procurement chain (see 6.3)
    install_activity_id: str        # links into the schedule graph

class Activity(BaseModel):          # construction/commissioning schedule node
    activity_id: str
    name: str
    kind: Literal["CONSTRUCTION", "INSTALL", "COMMISSION", "MILESTONE", "EXTERNAL"]
    duration: "DurationDistribution"   # point distributions allowed
    predecessors: list[str]         # activity ids, or "item:<item_id>:ON_SITE"
    earliest_start: date | None = None
    item_id: str | None = None
```

### 6.2 The response envelope (every tool returns this)
```python
class Envelope(BaseModel, Generic[T]):
    specialist: Literal["extractor","forecaster","reliability","simulator","planner","award","suite"]
    tool: str
    version: str                    # package version + model version
    request_id: str                 # uuid4
    as_of: date
    result: T
    confidence: "Confidence"
    provenance: list["Provenance"]  # top-level sources; nested results carry their own too
    needs_human: bool
    human_reason: str | None
    warnings: list[str] = []
    timing_ms: int
    llm_usage: "LLMUsage | None" = None   # tokens in/out, model, est. cost USD
    seed: int | None = None
```

### 6.3 Procurement stage chain
Every item moves through the same ordered chain. An item may skip a stage that doesn't apply, recorded as a zero-duration point.

| Order | Stage | Meaning | Typical evidence |
|---|---|---|---|
| 1 | `SUBMITTAL_PREP` | Vendor prepares shop drawings and data sheets | Vendor email "drawings by…" |
| 2 | `SUBMITTAL_REVIEW` | Engineer/owner review and approval (may loop) | Approval letter |
| 3 | `RELEASE` | Released for fabrication (milestone, 0 duration) | Release notice |
| 4 | `FABRICATION` | Factory build; the dominant lead time | Vendor promised ship date |
| 5 | `FAT` | Factory acceptance test (commissioning Level 1) | FAT scheduled or passed |
| 6 | `SHIPPING` | Transit to site | Shipment notice, tracking |
| 7 | `ON_SITE` | Delivered (milestone) | Delivery receipt |

```python
class Stage(str, Enum):
    SUBMITTAL_PREP="SUBMITTAL_PREP"; SUBMITTAL_REVIEW="SUBMITTAL_REVIEW"; RELEASE="RELEASE"
    FABRICATION="FABRICATION"; FAT="FAT"; SHIPPING="SHIPPING"; ON_SITE="ON_SITE"

class StageRecord(BaseModel):
    stage: Stage
    status: Literal["NOT_STARTED","IN_PROGRESS","COMPLETE"]
    actual_start: date | None = None
    actual_finish: date | None = None
    planned_finish: date | None = None     # baseline schedule
```

### 6.4 Distributions (the shared probabilistic currency)
**Rule:** every uncertain quantity is a `DurationDistribution` or `DateDistribution`, and every one must support a quantile function `ppf(u)`. That is how the copula and the simulator consume any family.

```python
class DurationDistribution(BaseModel):
    unit: Literal["days"] = "days"
    family: Literal["point","lognormal","shifted_lognormal","student_t","quantile_table"]
    params: dict[str, float]          # point:{value}; lognormal:{mu,sigma}; shifted_lognormal:{mu,sigma,shift}
                                      # student_t:{df,loc,scale}; quantile_table: use `quantiles`
    quantiles: dict[str, float]       # REQUIRED for all families: p05,p10,p25,p50,p75,p80,p90,p95
    mean: float
    std: float
    lower_bound: float = 0.0          # truncation (e.g. elapsed time for in-progress stages)
    calibration: "CalibrationInfo | None" = None
    provenance: list["Provenance"]

class DateDistribution(BaseModel):
    anchor: date                      # usually as_of
    offset: DurationDistribution      # days after anchor
    def quantile_dates(self) -> dict[str, date]: ...

class CalibrationInfo(BaseModel):
    method: Literal["none","split_conformal","mondrian_conformal","variance_recalibration"]
    nominal_levels: list[float]       # e.g. [0.5, 0.8, 0.9]
    calib_set_size: int
    empirical_coverage: dict[str, float]  # measured on the calibration fold
```
- `quantile_table` uses monotone linear interpolation of `quantiles`, with log-linear tails beyond p05/p95. `ppf` is implemented once in `ers/common/dist.py`.
- Raw samples are never passed between specialists over MCP (too large). The simulator re-samples from parameters with a seed.

### 6.5 Evidence and promise events
```python
class Document(BaseModel):
    doc_id: str
    kind: Literal["EMAIL","CALL_TRANSCRIPT","VENDOR_LETTER","PO_TABLE","SCHEDULE_EXPORT","AUDIO"]
    received_at: datetime
    sender: str | None                # synthetic address/ID only
    subject: str | None
    text: str                         # full text (transcripts include [mm:ss] timestamps)
    source_path: str                  # file path in data/
    is_synthetic: bool = True

class PromiseEvent(BaseModel):
    event_id: str
    item_id: str | None               # None if linking failed → needs_human
    vendor_id: str | None
    stage: Stage                      # which milestone the promise is about (e.g. FAT, ON_SITE)
    promised_date: date | None        # None if only vague ("end of next month" → resolved or AMBIGUOUS)
    stated_at: date                   # when the promise was made (message date)
    horizon_days: float | None        # promised_date − stated_at
    date_resolution: Literal["EXPLICIT","RELATIVE_RESOLVED","VAGUE_RESOLVED","UNRESOLVED"]
    raw_quote: str                    # exact substring of Document.text
    quote_span: tuple[int, int]       # char offsets, verified programmatically
    link: "LinkResult"
    flags: list[Literal["AMBIGUOUS_DATE","AMBIGUOUS_LINK","CONFLICT","CONDITIONAL","RETRACTION"]]
    confidence: "Confidence"
    provenance: list["Provenance"]

class LinkResult(BaseModel):
    candidates: list[tuple[str, float]]   # (item_id, score), sorted descending
    method: list[Literal["EXACT_TAG","PO_LINE","FUZZY_DESCRIPTION","VENDOR_CONTEXT","THREAD_CONTEXT"]]
    link_confidence: float
```

### 6.6 Provenance and confidence
```python
class Provenance(BaseModel):
    source_type: Literal["DOCUMENT","RECORDING","DATASET_ROW","BENCHMARK","WEBSITE","MODEL","INPUT","HUMAN"]
    ref: str                          # doc_id / dataset path / URL / model name+version / approval id
    locator: str | None               # "line 14", "chars 220-268", "row 1832", "00:01:12", "p.3"
    quote: str | None                 # short supporting quote, where applicable
    note: str | None                  # e.g. "posterior after 12 resolved promises"

class Confidence(BaseModel):
    score: float                      # 0..1, "probability this answer is decision-grade"
    basis: str                        # how it was computed, human-readable
    components: dict[str, float]      # the measured ingredients
```

### 6.7 Beliefs, risk, actions, plans
```python
class StageBelief(BaseModel):
    stage: Stage
    duration: DurationDistribution | None      # for stages yet to run
    finish_date: DateDistribution | None       # when anchored by a promise
    sources: list[Literal["ACTUAL","FORECASTER","RELIABILITY","FUSED","INPUT"]]
    disagreement_z: float | None               # |inside − outside| standardized

class ItemBelief(BaseModel):
    item_id: str
    completed: list[StageRecord]
    remaining: list[StageBelief]
    correlation_factors: dict[str, float]      # factor_id → loading λ (e.g. {"fac_V03_F1":0.4,"cmdty_GOES":0.3})
    provenance: list[Provenance]

class EnergizationRisk(BaseModel):
    target: date
    p_on_time: float
    quantile_dates: dict[str, date]            # p10 p50 p80 p90
    expected_delay_days: float
    expected_delay_cost: float                 # E[L]
    cvar90_delay_cost: float                   # mean L over worst 10% of scenarios
    mc_standard_errors: dict[str, float]
    item_risk: list["ItemRisk"]
    correlation_mode: Literal["independent","copula"]
    n_scenarios: int

class ItemRisk(BaseModel):
    item_id: str
    shapley_cost: float                        # $ share of E[L] − L(plan)   (sums across items)
    shapley_ci95: tuple[float, float]
    criticality_index: float                   # P(item chain on critical path)
    cruciality: float                          # Spearman corr(item delay, T_E)
    p_late_vs_roj: float

class Action(BaseModel):                       # INPUT catalog; never invented by the optimizer
    action_id: str
    kind: Literal["EXPEDITE","AIR_FREIGHT","ALT_SOURCE","RESEQUENCE","TEMP_POWER","CHASE"]
    item_id: str | None
    stage: Stage | None
    cost: float
    effect: dict[str, Any]                     # kind-specific (§7.5.2)
    reversible: bool
    source: Provenance                         # the quote/offer document it came from
    exclusive_group: str | None                # at most one action per group

class RecoveryPlan(BaseModel):
    chosen: list["ProposedAction"]
    expected_cost_before: float                # E[L] with no actions
    expected_cost_after: float                 # E[L | plan] + Σ cost (out-of-sample)
    p_on_time_before: float
    p_on_time_after: float
    p_beats_runner_up: float
    runner_up: list[str]
    solver: Literal["greedy","milp_saa","enumeration"]

class ProposedAction(BaseModel):
    action_id: str
    status: Literal["PROPOSED","PENDING_APPROVAL","APPROVED","REJECTED","COMMITTED"]
    marginal_benefit: float                    # ΔE[L] attributable (greedy order)
    days_gained_p50: float
    requires_approval: bool
    approval_id: str | None
    rationale: str                             # templated from numbers, not free LLM text

class ChaseItem(BaseModel):
    vendor_id: str
    item_id: str
    question: str                              # templated, e.g. "Confirm FAT date for SG-B-02"
    evoi: float                                # $ expected value of the answer
    evoi_ci95: tuple[float, float]
    why: str
```

---

## 7. The six specialists in detail

Each specialist subsection covers: purpose → inputs → outputs → method (with the maths) → confidence and hand-off → provenance → failure modes → MCP tools → definition of done.

### 7.1 S1, Evidence Extractor (owner: Preeti)

**Purpose.** Turn unstructured vendor communication into structured, verified, linked `PromiseEvent`s. This is the only specialist that uses an LLM.

**Inputs.** `documents: list[Document]` and `registry` (items, POs, vendors, so it can link references). Plus an optional `thread_context` (earlier events in the same email thread).

**Outputs.** `list[PromiseEvent]` and `list[ReviewTask]` (things a human must resolve).

**Method:**
1. **Deterministic pre-pass:**
   - parse metadata (date, sender);
   - normalize whitespace while keeping a char-offset map back to the original;
   - regex candidates: item tags (`[A-Z]{2,4}-[A-Z]-\d{2}`), PO numbers (`PO-\d+`), PO line references;
   - date-like strings (via `dateparser`, with the message date as the relative base).
2. **LLM structured extraction** (Claude via the Anthropic Python SDK, `client.messages.parse(..., output_format=ExtractionBatch)`, which gives a Pydantic-validated result). The prompt rules:
   - extract **only explicit commitments or status statements** about dates or stages;
   - copy `raw_quote` **verbatim**;
   - give the date exactly as written plus a resolved ISO date, with `date_resolution` set accordingly;
   - **never** infer a date that isn't stated;
   - mark conditional statements ("if drawings are approved by Friday") as `CONDITIONAL`;
   - mark retractions ("the previous date no longer holds") as `RETRACTION`;
   - output nothing rather than guess.
3. **Quote verification (anti-hallucination guard).** `raw_quote` must occur in `Document.text`: exact match after whitespace normalization, or rapidfuzz partial ratio ≥ 98 with the span located. On failure the event is **dropped** and logged as `REJECTED_UNVERIFIED_QUOTE`. Target: zero unverified quotes reach the output.
4. **Date validation:**
   - the resolved date must parse;
   - a future commitment must be ≥ `stated_at`;
   - `horizon_days` is computed;
   - "end of month" or "next week" → `VAGUE_RESOLVED` with a resolution rule recorded (end of month → last business day);
   - unresolvable → `UNRESOLVED` plus a `ReviewTask`.
5. **Record linking:** score each candidate item:
   ```
   score = 1.00 if exact tag match
         | 0.95 if PO number + line match
         | 0.6·fuzzy(description, item.description) + 0.2·[vendor matches] + 0.2·[hall/location matches]
           (rapidfuzz token_set_ratio / 100 for fuzzy)
   link_confidence = top1 − top2  (margin), capped to [0,1], times top1
   ```
   If the vendor sender maps to a single open item in the category, add a `VENDOR_CONTEXT` boost of 0.1. Thread context: an item referenced earlier in the same thread adds a `THREAD_CONTEXT` boost of 0.1. If top1 < 0.6 or margin < 0.15 → `AMBIGUOUS_LINK` plus a `ReviewTask`.
6. **Conflict detection.** Two events for the same (item, stage) from different documents within 7 days whose dates differ by more than 7 days → both flagged `CONFLICT`. Neither is discarded.

**Confidence:**
```
c_date  = {EXPLICIT: 0.95, RELATIVE_RESOLVED: 0.85, VAGUE_RESOLVED: 0.6, UNRESOLVED: 0.0}
c_quote = 1.0 if exact match else 0.9 (fuzzy ≥ 98)
c_link  = link_confidence
confidence = c_date · c_quote · c_link,   needs_human if < 0.6 or any of {AMBIGUOUS_*, CONFLICT}
```
The LLM's own opinion of its confidence is **not** used.

**Provenance.** Each event gets `DOCUMENT(ref=doc_id, locator="chars a-b; line n", quote=raw_quote)` plus `MODEL(ref="<model id>")`. For transcripts the locator includes the `[mm:ss]` timestamp; for audio, `RECORDING`.

**Failure modes and handling:**
- LLM API error → retry with backoff (SDK default 2 retries); then mark the documents `EXTRACTION_FAILED` and continue the pipeline with the remaining evidence. The audit log records it.
- Refusal (`stop_reason == "refusal"`) → treat as a failure for that document.
- Very long document → chunk by paragraphs with overlap; quotes are verified against the full text.

**MCP tools:**
- `extract_promises(documents, registry, thread_context?) -> Envelope[ExtractionResult]`
- `link_reference(text, registry) -> Envelope[LinkResult]`

**Model.** Free and local by default (decision 30 Nov): an open-weight model served by Ollama on our own machine (`qwen2.5:3b` by default, `ERS_LOCAL_MODEL` to change), with a no-model rule extractor as fallback (`ERS_LLM_BACKEND=auto|ollama|rules`). A Claude backend exists as an opt-in only (`ERS_LLM_BACKEND=anthropic`); no paid API is used in development, evaluation or the demo.

**Definition of done:**
- on the labelled synthetic set (§10 E6): precision ≥ 0.9, recall ≥ 0.85, date accuracy ≥ 0.95 on EXPLICIT dates, link accuracy ≥ 0.9;
- **unverified quotes in output = 0**;
- cost and latency per document measured.

---

### 7.2 S2, Lead-Time Forecaster (owner: Antareep)

**Purpose.** For any item and stage, give a **calibrated** duration distribution (the outside view, from the reference class), explain what drives it, and give probabilistic order-by dates.

**Inputs.** Item spec (category, attributes, vendor optional), `as_of`, stage status (elapsed days if in progress), and the training history (from `data/generated/<id>/history/` or any compatible table).

**Outputs.** `ItemForecast { stage → DurationDistribution, drivers, data_sufficiency }`, and `OrderByResult`.

**Method:**

*Model (per stage s, log scale):*
```
log y = β_s,cat  +  Σ_k β_s,k · x_k  +  u_s,manufacturer  +  ε,     ε ~ N(0, σ²_s,cat)
  y        = stage duration in days (FABRICATION dominates)
  x_k      = features: custom_design (bool), voltage_class (ordinal), rating_bucket (ordinal),
             quantity (log), order_quarter (market-tightness proxy), vendor backlog proxy (if given)
  u_m      = manufacturer random effect, partially pooled: u_m ~ N(0, τ²)
```
Fit the model as ridge-regularized log-linear regression, or a simple empirical-Bayes random effect (shrink each manufacturer's mean residual toward 0 with weight `n_m / (n_m + σ²/τ²)`). Both are closed form and fast. Gradient-boosted quantile models are an optional comparison, not the default: interpretability matters for "explain what drives them".

*Calibration: split conformal on normalized log residuals, per category (Mondrian):*
```
Split history: train (60%) / calibration (20%) / test (20%), split by project (not by row) to avoid leakage.
On calibration rows: r_j = (log y_j − μ̂_j) / σ̂_j
For each two-sided level 1−α ∈ {0.5, 0.8, 0.9}:
   lower q̂_lo = empirical quantile of r at level  α/2   with finite-sample correction
   upper q̂_hi = empirical quantile of r at level 1−α/2 with finite-sample correction
   (correction: use the ⌈(n+1)·level⌉/n order statistic)
Interval:  [exp(μ̂ + q̂_lo σ̂), exp(μ̂ + q̂_hi σ̂)]
```
The calibrated quantiles fill `DurationDistribution.quantiles`, with family `quantile_table`, so the asymmetry is kept. Per-category conformal (Mondrian) is used when the category has ≥ 30 calibration rows; otherwise pooled, plus a warning.

*Truncation for in-progress stages:* if a stage started `e` days ago and isn't finished, sample from the conditional distribution `y | y > e` by inverse-CDF on `[F(e), 1]`. The remaining duration is `y − e`.

*Drivers ("what drives them"):* report each feature's multiplicative effect `exp(β_k · x_k)` with sign and size, e.g. "custom design ×1.34 (+34%)", "manufacturer effect ×1.12 (12 past orders)", and the category baseline. Each driver cites the history rows used (`DATASET_ROW`) and the benchmark that set the category baseline (`BENCHMARK`).

*Probabilistic order-by date (not yet ordered):*
```
chain = Σ durations of SUBMITTAL_PREP … SHIPPING   (Monte Carlo sum of the stage distributions)
order_by(α) = ROJ − Q_chain(α)        e.g. α = 0.9 → order by this date to arrive on time with 90% probability
```

**Confidence:**
```
n_eff        = number of training rows with the same category (and manufacturer if given)
c_data       = min(1, n_eff / 50)
c_calib      = 1 − |empirical_coverage_80 − 0.80| / 0.20       (from the calibration fold)
c_ood        = 0 if category unseen or any feature outside the training range (then needs_human) else 1
confidence   = c_data · c_calib · c_ood
```

**Provenance.** `DATASET_ROW` (history file + row ids summarized), `BENCHMARK` (category baseline, with URL), `MODEL` (fit id, seed).

**Failure modes:**
- unseen category → return the benchmark-only wide prior and set `needs_human`;
- too little history → shrink to the category level and warn.

**MCP tools:**
- `forecast_lead_time(item, as_of, stage_status?) -> Envelope[ItemForecast]`
- `order_by_date(item, roj_date, confidence_level=0.9) -> Envelope[OrderByResult]`
- `explain_forecast(item) -> Envelope[DriverBreakdown]`
- `fit_forecaster(history_ref) -> Envelope[FitReport]`: retrains, and returns calibration metrics

**Definition of done:**
- on held-out projects, the empirical coverage of the 50/80/90% intervals is within ±3 percentage points of nominal (E1);
- drivers listed;
- order-by date works.

---

### 7.3 S3, Promise Reliability Scorer (owner: Antareep)

**Purpose.** Answer *"Is this vendor safe to trust with a critical date?"* Learn each vendor's habitual slip from the history of its promises, give the **Promise Integrity Score**, and convert a live promise into a realistic date distribution (the inside view). Then fuse it with S2's outside view.

**Key idea.** A vendor's promised date is a **forecast**. The martingale model of forecast evolution (Heath & Jackson 1994; Graves et al. 1986) says that an *honest, well-informed* forecaster's revisions are unpredictable: mean zero, uncorrelated. A vendor whose dates keep slipping in the same direction is **biased**, and the bias can be measured and corrected.

**Data.** For each resolved promise `k` (the actual date `A` is now known):
- `t_k` = date the promise was made;
- `p_k` = promised date;
- `h_k = p_k − t_k`, the horizon in days (> 0);
- `e_k = A − p_k`, the slip in days (positive = late).

**Model (per vendor v, per milestone type):**
```
e_k = b_v · h_k  +  σ_v · sqrt(h_k) · ε_k ,   ε_k ~ N(0,1)
```
- `b_v` = **optimism bias**: the fraction of the remaining horizon by which this vendor's promises run late. For example, 0.15 means a promise 100 days out lands about 15 days late on average.
- `σ_v·sqrt(h)` = noise that grows with horizon, as in a random walk; this is the forecast-evolution assumption.

Divide by sqrt(h) to get a regression through the origin:
```
z_k = e_k / sqrt(h_k) = b_v · x_k + σ_v · ε_k ,   x_k = sqrt(h_k)
```
**Conjugate Normal-Inverse-Gamma posterior** (closed form, updates instantly):
```
Prior:      σ² ~ InvGamma(a0, b0),   b | σ² ~ N(m0, σ² / κ0)
            m0 = category-level bias b̄_cat (empirical Bayes from all vendors in the category)
            κ0 = pooling strength (fit by marginal likelihood, or default 4)
After n observations (with weights w_k, see below):
            Λn = κ0 + Σ w_k x_k²
            mn = (κ0 m0 + Σ w_k x_k z_k) / Λn
            an = a0 + (Σ w_k) / 2
            bn = b0 + ½ ( Σ w_k z_k² + κ0 m0² − Λn mn² )
Posterior of the bias:  b_v ~ Student-t( df = 2an, loc = mn, scale² = bn / (an Λn) )
```
*Weights:* several promises on the same item are correlated, so each item's promises are weighted `w_k = 1 / (number of promises for that item)`. Each item then counts once. This is a documented simplification.

**Predictive distribution for a live promise** (promised date `p`, made at `t`, horizon `h = p − t`):
```
slip e | data  ~  Student-t( df = 2an,  loc = h · mn,  scale² = (bn/an) · h · (1 + h/Λn) )
milestone date  =  p + e      (truncated below at as_of if not yet happened)
```
The live promise becomes a `DateDistribution` (`student_t` family plus quantiles).

**Promise Integrity Score (PIS):**
```
PIS_v = P( |b_v| ≤ τ_tol | data )        τ_tol = 0.05 (5% of horizon), from the Student-t posterior
Label:
  INSUFFICIENT_DATA   if effective n < 3
  OPTIMISTIC          if P(b_v > τ_tol)  ≥ 0.8
  PADDED (sandbagger) if P(b_v < −τ_tol) ≥ 0.8
  RELIABLE            if PIS_v ≥ 0.6
  UNCERTAIN           otherwise
```
**Revision momentum (martingale test):** for vendors with repeated revisions on the same items, compute revisions `Δ_j = p_{j+1} − p_j`, normalized by `sqrt(gap between revisions)`. Report:
- the mean normalized revision, with a t-statistic (nonzero mean → biased);
- the lag-1 autocorrelation of revisions (positive → after one slip, more slips follow);
- `P(next revision is a slip | last was a slip)`, estimated with a Beta(1,1) prior.

These give a plain-English sentence: "Vendor-C's dates have slipped 9 times in a row on 4 items; after a slip, 82% of next updates slip again."

**Fusing inside and outside views (reference class forecasting).** For a milestone with a live promise:
- **inside view**: the S3 predictive `Q_in(u)`;
- **outside view**: S2's distribution for the same milestone, `Q_out(u)`, built by summing the remaining stage durations from the stage start or `as_of`.

They are fused by **quantile averaging** (Vincentization), which keeps skew:
```
w = Var_out / (Var_in + Var_out)          (more weight to the tighter view)
Q_fused(u) = w · Q_in(u) + (1 − w) · Q_out(u)
Disagreement:  z = |median_in − median_out| / sqrt(Var_in + Var_out)
               z > 2 → flag "Vendor promise inconsistent with reference class" (CONFLICT), lower confidence;
               z > 3 → needs_human
```
This is how the suite handles specialists disagreeing: the disagreement is caught, quantified and surfaced, never silently averaged away.

**Confidence:**
```
c_n     = min(1, n_eff / 10)
c_width = 1 / (1 + posterior_sd(b_v) / 0.05)
c_agree = 1 if z ≤ 2 else 0.5 if z ≤ 3 else 0.2
confidence = c_n · c_width · c_agree
```

**Provenance.**
- the resolved-promise rows used (`DATASET_ROW`, count plus ids);
- the live promise's `PromiseEvent` provenance (`DOCUMENT` quote);
- `MODEL` with the posterior parameters.

**MCP tools:**
- `score_vendor(vendor_id, history?) -> Envelope[VendorReliability]`: PIS, label, posterior, momentum, plain-English summary
- `adjust_promise(promise_event, history?) -> Envelope[DateDistribution]`
- `fuse_belief(promise_dist, reference_dist) -> Envelope[StageBelief]`
- `update_with_actual(vendor_id, promise_event_id, actual_date) -> Envelope[VendorReliability]`: online update; idempotent on `(promise_event_id)`

**Definition of done:**
- on generated worlds with known injected `b_v` (§10 E2), the correlation between true and posterior-mean bias is ≥ 0.8 with ≥ 8 resolved promises per vendor;
- label accuracy ≥ 85%;
- posterior updates are O(1) per observation.

---

### 7.4 S4, Energization Risk Simulator (owner: Antareep)

**Purpose.** Combine every item belief, the schedule graph and correlated shocks into the **probability of hitting the energization date**, the expected and tail delay cost, and **who owns the risk**.

**Inputs.**
- `Project` (`D`, `c`)
- `list[ItemBelief]`
- `list[Activity]` (construction, install, commissioning, milestones, external such as the utility date)
- correlation settings
- committed actions (from state)
- `n_scenarios` (default 10,000)
- `seed`

**Graph.** Each item contributes its remaining stage nodes. `ON_SITE` connects to the item's install activity. Install feeds the commissioning activities: L2 inspection, then L3 start-up, L4 functional test, L5 IST. Those feed the `ENERGIZATION` milestone. The utility energization date is an `EXTERNAL` activity with its own distribution. Installation also waits for construction readiness (an electrical room ready date, for example).

**Sampling with correlated shocks (one-factor Gaussian copula per factor type):**
```
For each scenario s and each uncertain duration j (an item stage or an activity):
   Z_j = Σ_f λ_{j,f} · G_f  +  sqrt(1 − Σ_f λ²_{j,f}) · ε_j        G_f, ε_j ~ N(0,1) iid
   U_j = Φ(Z_j)
   d_j = ppf_j(U_j)                       # each duration keeps its own marginal
Factors f:  factory (one per vendor factory: items made in the same plant share a shock),
            commodity (e.g. "grain-oriented electrical steel" for transformers, "copper" for switchgear/busway),
            logistics (port/region)
Default loadings (assumptions, documented, sensitivity-tested): factory 0.4, commodity 0.25, logistics 0.2
Constraint: Σ_f λ² < 1 for every j.
```
`correlation_mode="independent"` sets all λ = 0. The dashboard shows both modes, because ignoring correlation underestimates the tail (van Dorp & Duffey 1999).

**Forward pass (vectorized):** process nodes in topological order, as numpy arrays of length `N`:
```
start_j  = max( earliest_start_j , max_{i ∈ pred(j)} finish_i )
finish_j = start_j + d_j
T_E      = finish_ENERGIZATION
L        = c · max(0, T_E − D)
```

**Outputs:**
- `p_on_time = mean(T_E ≤ D)`;
- quantile dates P10/P50/P80/P90;
- `E[L]` and its Monte Carlo standard error, `sd(L)/sqrt(N)`;
- `CVaR90 = mean(L | L ≥ VaR90)`, the average cost in the worst 10% of futures;
- **criticality index** `CI_i` = fraction of scenarios where item i's chain lies on the critical path. Found by back-tracking the argmax predecessor from `ENERGIZATION`; ties broken by node order;
- **cruciality** = Spearman correlation between item i's arrival delay and `T_E`;
- `p_late_vs_roj` per item.

**Shapley risk ownership** (Gonçalves-Dosantos, García-Jurado & Costa, "sharing delay costs in stochastic projects"):
```
Players: items i ∈ N  (≈ 30–60)
For coalition S ⊆ N:  X^S = scenario matrix where the items in S have their remaining durations
                     fixed to PLAN (baseline planned durations / promised dates), others random.
v(S) = E[L(X)] − E[L(X^S)]          # risk removed if items in S went exactly to plan
v(∅) = 0,  v(N) = E[L] − L(plan)    # total risk premium to be shared
φ_i  = Shapley value of v           # $ of expected delay cost owned by item i;  Σ_i φ_i = v(N) exactly
```
*Estimator:*
- permutation sampling with **common random numbers**: the same scenario matrix for every coalition, which removes most of the variance;
- `M` random permutations; each walk adds items one at a time and records the marginal `v(S ∪ {i}) − v(S)`;
- for variance reduction, use antithetic permutations (each permutation and its reverse);
- report `φ_i` with a 95% CI across permutations;
- defaults: `M = 200`, `N = 2,000` scenarios for Shapley (fewer than the main run), with vectorized forward passes. If the latency budget is exceeded, fall back to an `N = 1,000`, `M = 100` estimate and report wider CIs.

*Why not just the criticality index?* CI counts how often an item is on the critical path, not how much time it costs. A 1-day item can score 100% while owning almost no delay cost. Shapley shares are **in dollars** and **add up** to the total. The dashboard shows both, and the demo uses a constructed example where they disagree.

**Confidence:**
```
c_mc     = 1 − min(1, MCSE(E[L]) / (0.05 · E[L] + 1))
c_inputs = expected-loss-weighted mean of the input belief confidences
confidence = c_mc · c_inputs;   needs_human if any top-5 risk item has belief confidence < 0.5
```

**Provenance.** `INPUT` (the item beliefs, each with its own provenance chain), `MODEL` (simulator version, seed, N, correlation settings).

**MCP tools:**
- `simulate_energization(project, beliefs, activities, settings) -> Envelope[EnergizationRisk]`
- `attribute_risk(project, beliefs, activities, settings) -> Envelope[list[ItemRisk]]`
- `compare_correlation(...) -> Envelope[{independent: EnergizationRisk, copula: EnergizationRisk}]`
- `what_if(project, beliefs, activities, overrides) -> Envelope[EnergizationRisk]`: e.g. "what if SG-B-02 ships 3 weeks late?"

**Performance budget.** Main run (N = 10k, about 400 nodes) under 2 s. Shapley (n = 40, M = 200, N = 2k) under 60 s on a laptop. Precompute the topological order once; use float32 arrays.

**Definition of done:**
- an exact Shapley (enumeration) test for n ≤ 8 matches the permutation estimator within CI;
- efficiency `Σφ = v(N)` within 1%;
- the CI-versus-Shapley counterexample is reproduced;
- copula mode widens P90 on a correlated test case.

---

### 7.5 S5, Recovery & Chase Planner (owner: Antareep)

**Purpose:**
1. choose which recovery actions to buy within a budget, maximizing expected delay cost avoided minus spend;
2. decide **whom to call next**, by expected value of information.

#### 7.5.1 Inputs
`project`, `beliefs`, `activities`, `action_catalog: list[Action]` (only from input data, §8.3), `budget`, `approval_policy`, `call_budget_per_day` (default 5).

#### 7.5.2 Action effect models

| Kind | `effect` fields | Effect in each scenario s |
|---|---|---|
| `EXPEDITE` | `stage`, `days_saved` (dist or point), `p_success` | With probability `p_success` (Bernoulli per scenario), duration −= days_saved, floored at a minimum |
| `AIR_FREIGHT` | `shipping_duration` (dist) | Replace the SHIPPING distribution |
| `ALT_SOURCE` | `alt_vendor_id`, `alt_item_forecast` (must come from S2 on the alt's data), `cancel_fee` | Replace the item's remaining chain; cost = price delta + cancel fee; **irreversible** |
| `RESEQUENCE` | `edge_changes` (add/remove predecessor arcs, defined by the scheduler in input) | Change the graph; evaluated by enumeration |
| `TEMP_POWER` | `bypass_node`, `activity` or `activities`, `reattach_to` or `reattach`, `daily_cost`, `max_days` | Energization no longer waits on the bypassed node; cost = daily_cost × days used; evaluated by enumeration |
| `CHASE` | `vendor_id`, `item_id`, `stage` | Information action (§7.5.4) |

#### 7.5.3 Recovery optimization
**Stage A, greedy with common random numbers** (always run; fast; also the fallback):
```
A = ∅;  scenarios = fixed matrix (N = 4,000, seed)
repeat:
   for each feasible a ∉ A (budget, exclusive groups):
       gain(a) = E[L | A] − E[L | A ∪ {a}] − cost(a)
   pick a* = argmax gain;  stop if gain(a*) ≤ 0 or budget exhausted
   A = A ∪ {a*}
```
**Stage B, sample-average-approximation MILP** (for EXPEDITE / AIR_FREIGHT / ALT_SOURCE; solves for interactions that greedy misses, e.g. two parallel paths that must both be fixed):
```
Scenarios s = 1..K (K = 300; durations pre-sampled, including each action's Bernoulli success)
Variables:  y_a ∈ {0,1}  (choose action a);   t_{j,s} ≥ 0  (finish time of node j in scenario s);  u_s ≥ 0 (days late)
Minimize    (c / K) Σ_s u_s  +  Σ_a cost_a · y_a
Subject to  for each arc i→j and scenario s:
               t_{j,s} ≥ t_{i,s} + d_{j,s} + Σ_{a affects j} (d'_{a,j,s} − d_{j,s}) · y_a
            t_{j,s} ≥ earliest_start_j + d_{j,s} + Σ_a (d'_{a,j,s} − d_{j,s}) · y_a     (source nodes)
            u_s ≥ t_{ENERG,s} − D
            Σ_a cost_a y_a ≤ B
            Σ_{a ∈ group g} y_a ≤ 1   for each exclusive group g
```
Minimization pushes every `t` to its smallest feasible value, which is exactly the longest path, so the linearization is exact. Because actions within a group are mutually exclusive, the per-node modifications never compound non-linearly. Solver: `scipy.optimize.milp` (HiGHS backend, already in scipy), with a 60 s time limit. Fall back to `highspy` or PuLP only if needed.
- **RESEQUENCE / TEMP_POWER**: solve once per variant (≤ 4 variants) and keep the best.
- **Out-of-sample check (avoids the optimizer's curse):** evaluate the chosen plan and the runner-up on a **fresh** scenario set (N = 10k, new seed). Report `expected_cost_after` and `p_beats_runner_up` = fraction of fresh scenarios where the plan's cost is lower, a paired comparison.

#### 7.5.4 Chase planner (expected value of information)
A call to a vendor reveals information: a fresh promise, or a status such as "FAT passed". It is worth making only if the answer could **change a decision**.
```
Current best: A0 = optimize(beliefs);  V0 = E[L | A0] + cost(A0)
For candidate query q = (vendor v, item i, stage s):
   Simulate R possible answers y_r (R = 16):
       y_r = a new promised date drawn from the predictive of the TRUE milestone date seen through vendor v's
             reliability (truth ~ current belief; promise = truth − bias·h + noise), i.e. what v would say
   For each y_r: update item i's belief with S3 (adjust_promise + fuse) → beliefs_r
                 A_r = optimize_greedy(beliefs_r);   V_r = E[L | A_r, beliefs_r] + cost(A_r)
   EVOI(q) = V0 − (1/R) Σ_r V_r          (≥ 0 in expectation; report Monte Carlo CI)
Rank queries by EVOI − call_cost; take the top `call_budget_per_day`.
```
**The insight to demo:** an item that is late but whose answer cannot change any action has EVOI ≈ 0, so don't call. An item whose answer could flip "air-freight or not" has a high EVOI, so call first.
**Speed-up:** consider only items with `φ_i` in the top 15, plus items with an open action; reuse common random numbers; greedy only.

#### 7.5.5 Approvals
Any action with `cost > 0` or `reversible == False` gets status `PENDING_APPROVAL` and an `approval_id`.
- `approve_action(approval_id, approver, decision, idempotency_key)` records the decision.
- An approved action becomes `COMMITTED` in state, and later beliefs include its effect.
- Repeating an approval with the same key does nothing. **No action is ever committed twice.**

**Confidence:**
```
c_robust  = p_beats_runner_up          (out-of-sample)
c_inputs  = confidence of S4 run
c_solver  = 1 if MILP optimal or greedy==MILP else 0.8 if time-limited
confidence = c_robust · c_inputs · c_solver;   needs_human always true for spending (approval), and
             additionally flagged "close call" if p_beats_runner_up < 0.65
```

**Rationale text.** Generated from numbers with templates, never free-form LLM text. Example: "Air-freight TX-A-01: costs $85k, saves 12 days at the median, cuts expected delay cost by $1.9M (95% CI $1.6–2.2M). Beats the next-best plan in 86% of 10,000 fresh scenarios. Source: freight quote doc_0412, line 6."

**MCP tools:**
- `recommend_recovery(project, beliefs, activities, catalog, budget) -> Envelope[RecoveryPlan]`
- `plan_chases(project, beliefs, activities, catalog, call_budget) -> Envelope[list[ChaseItem]]`
- `evaluate_plan(project, beliefs, activities, action_ids) -> Envelope[EnergizationRisk]`
- `approve_action(approval_id, approver, decision, idempotency_key) -> Envelope[ApprovalRecord]` (suite server only)

**Definition of done:**
- MILP and greedy plans are evaluated out-of-sample;
- on generated worlds (§10 E3), ERS's realized cost beats all three baselines on average;
- EVOI ranking beats "chase all late items" under the same call budget (E5).

---

### 7.6 S6, Risk-Adjusted Award (owner: Antareep, maths; Preeti, tool wiring)

**Purpose.** Answer Kaya's own example: *"Vendor X's lowest-cost option and Vendor Y's fastest delivery, side by side: which do we pick?"* Award by **total risk-adjusted cost**. This doesn't level scope; it consumes already-leveled bids.

**Inputs.** `package` (item spec, ROJ, link into the project graph), `bids: list[Bid{vendor_id, price, quoted_lead_time_days or quoted_ship_date, validity, source}]`, `project`, `beliefs`, `activities`, `risk_aversion λ` (default 0).

**Method:**
```
For each bid b:
   inside  = S3.adjust_promise(quoted date, vendor_b)          (vendor's track record)
   outside = S2.forecast_lead_time(item, vendor_b)
   belief_b = S3.fuse_belief(inside, outside)
   risk_b   = S4.simulate(project with item := belief_b)        (common random numbers across bids)
   TRC_b    = price_b + E[L]_b + λ · CVaR90_b
Recommend argmin TRC.  P(best) = fraction of fresh scenarios where the bid has the lowest realized total cost.
needs_human if P(best) < 0.7, or any bid's vendor has INSUFFICIENT_DATA
```
**Output reasons** (templated): "Vendor-B (synthetic) is $180k cheaper, but its promises have run 22% late across 12 past orders. Expected delay cost rises by $1.2M, so Vendor-D is $1.02M better overall (P(best) = 0.81)."

**MCP tool:** `risk_adjusted_award(package, bids, project, beliefs, activities, risk_aversion=0) -> Envelope[AwardRecommendation]`

**Definition of done:** works on a generated bid set; the reasons include the price delta, the reliability evidence and the expected-cost delta, each cited.

---

## 8. Cross-cutting rules

### 8.1 Provenance (non-negotiable)
- Every `Envelope` has at least one `Provenance` entry. Every `DurationDistribution`, `PromiseEvent`, `ItemRisk`, `ProposedAction`, `ChaseItem` and `AwardRecommendation` carries its own.
- A Pydantic `model_validator` raises if `provenance` is empty. Tests cover this.
- Benchmark numbers carry the URL **and** a short quote from the source page.
- The dashboard shows provenance on hover or click for every number.

### 8.2 Confidence and human hand-off
- Confidence is computed from **measurable quantities** (sample sizes, calibration error, posterior width, Monte Carlo error, out-of-sample win rate, quote verification). An LLM's self-reported confidence is never used.
- Thresholds live in `config/thresholds.yaml`, never hard-coded. Defaults:
  - extractor 0.6
  - forecaster 0.5
  - reliability 0.5
  - simulator 0.5
  - planner close-call 0.65
  - award 0.7
- `needs_human = true` creates a `ReviewTask` in state with a reason, shown in the dashboard queue.

### 8.3 No fabrication: concrete rules
1. All generated vendors, factories and sites are named with a `(synthetic)` suffix or a `Vendor-A`-style label. **Never** generate real-sounding company names, and never attach real manufacturers' names to synthetic behaviour.
2. Item descriptions are generic specs ("480V 4000A switchboard", "2.5 MW diesel standby generator"). **No model or part numbers.**
3. Benchmark numbers come only from cited public sources, verified by a person. Anything unverified is marked `assumption: true` in the YAML and stated as such in the README and deck.
4. The extractor drops any event whose quote isn't found in the source text.
5. The optimizer and award specialists only choose among **actions and bids given in their input**. They never suggest a vendor, product or quote that isn't in the data.
6. LLM output is never displayed as fact unless it has been verified against a source (quote check) or is a templated rendering of computed numbers.

### 8.4 No built-in answers
- No pre-computed outputs, response caches or "demo paths". (The Edition 1 build had a `demo_cache`; that would break this rule.)
- Every demo number is computed live from generated inputs.
- The generator creates new projects from seeds. The eval harness runs on seeds never used in development (held-out seed range `≥ 10_000`).
- Specialists may not read `data/generated/*/_truth/`. Loaders raise `TruthAccessError` on such paths; only `ers/eval/` may read truth.

### 8.5 State, memory, restart, idempotency
- **State store:** SQLite at `state/ers.db` (one file, easy to reset), accessed through a thin repository layer. Tables: `projects, items, activities, documents, promise_events, vendor_posteriors, beliefs, runs, recommendations, approvals, review_tasks, audit_log, processed_events`.
- **Event processing:** the replayer feeds events in timestamp order. Each event has an `event_id`; `processed_events` records completion. On restart, the pipeline resumes from the first unprocessed event.
- **Idempotency:**
  - `update_with_actual` is keyed by `promise_event_id`;
  - `approve_action` is keyed by `idempotency_key`;
  - recommendations get a deterministic ID from (project, as_of, input hash, seed).
- **Demo of resilience:** kill the replayer mid-run → restart → it resumes, with no duplicate approvals or updates and identical results for identical seeds.

### 8.6 Audit log
Every tool call appends: `ts, caller (mcp client name / api), tool, request_id, input_sha256, output_summary, needs_human, confidence, provenance_count, timing_ms, llm_model, tokens_in, tokens_out, est_cost_usd, error`. The dashboard has an Audit page. Logs never contain secrets.

### 8.7 Privacy and offline mode
- No real people. Synthetic names, IDs and voices only; no real addresses or phone numbers.
- Only S1 needs a model. Everything else is local maths, which runs offline by design.
- *Stretch:* S1 offline via a local open-weight model (Ollama). Measure accuracy against cloud on E6 and state the hardware used. Only claim "private deployment" if this is shown working fully offline.

### 8.8 Configuration
`config/settings.yaml` (scenarios, seeds, copula loadings, Shapley M/N, solver limits, model IDs), `config/thresholds.yaml`, `.env` (`ANTHROPIC_API_KEY`, `ERS_LLM_MODEL`). Never commit `.env`. *Note: the Edition 1 folder had a committed `.env` and a GCP service-account key. Do not copy that folder into this repo.*

---

## 9. Data: synthetic generator and public benchmarks

### 9.1 Why synthetic, and how we stay honest
Kaya's rules forbid confidential client data, and no public dataset of vendor promise histories exists. So we build a **parameterized world generator**:
- anchored to public benchmarks;
- with a hidden ground truth;
- able to create unlimited fresh projects.

The engine never sees the truth, and the eval harness measures how well the engine recovers it. That is how we prove the engine works on problems it hasn't seen.

### 9.2 Generator outputs (per seed) → `data/generated/<project_id>/`
```
manifest.json            # seed, parameters, benchmark versions, generator version, counts
project.json             # Project
vendors.json, factories.json
items.json               # Items with stage records as of as_of
activities.json          # schedule graph
pos.csv                  # PO table (po_id, line, item tag, vendor, order date, price)
history/orders.csv       # past completed orders: category, attributes, vendor, stage durations (actuals)
history/promises.csv     # past promise sequences: item, vendor, stage, stated_at, promised_date, actual_date
documents/*.txt|*.eml    # vendor emails, call transcripts, letters (rendered from templates)
events/stream.jsonl      # time-ordered future events for the replayer (docs arriving, actuals)
catalog/actions.json     # expedite/air/alt-source/resequence/temp-power offers, each with a source doc
catalog/bids.json        # (for S6 demo) leveled bids with source docs
_truth/                  # HIDDEN: true vendor biases, true durations, true future, labels for E6
```

### 9.3 Generative model (the hidden truth)
1. **Project:**
   - 1–3 halls;
   - per hall: 1–2 MV switchgear lineups, 4–8 LV switchboards, 2–4 unit-substation transformers, 4–10 generators, 4–8 UPS modules, 3–6 chillers, plus busway;
   - campus: 1–2 main power transformers.
   - Total 30–60 long-lead items.
   - `D` is set so that the baseline P(on time) is 35–70%, an interesting regime.
   - `c` is drawn from the cited range, or fixed at a stated demo value.
2. **Vendors:** 8–15 synthetic vendors, each serving 1–3 categories with 1–2 factories.
   - True bias `b_v ~ N(0.10, 0.08²)` (most are somewhat optimistic).
   - Force one honest vendor (`|b| < 0.02`), one strong optimist (`b ≈ 0.25`) and one padder (`b ≈ −0.10`, clearly beyond the ±0.05 tolerance so it is identifiable).
   - Noise `σ_v ~ U(0.6, 1.6)` (in sqrt-day units).
3. **Durations:** per category and stage, a lognormal whose median comes from `data/benchmarks/lead_times.yaml` and whose dispersion comes from the benchmark range (P90/P50 ratio → σ).
   - Feature multipliers: custom ×U(1.2, 1.4); higher voltage class ×U(1.1, 1.3).
   - Manufacturer effect `u_m ~ N(0, 0.1²)`.
   - Correlated factory, commodity and logistics shocks via the same copula as S4, with *true* loadings drawn around the defaults. Truth and model differ on purpose, which tests robustness.
4. **Promises:** for each item and milestone, the vendor issues promises at random times (Poisson, every 2–6 weeks), each `p = true_date − b_v·h − σ_v·sqrt(h)·ε` (the inverse of S3's model).
   - **Misspecification on purpose:** 20% of vendors get a "late-revealing" pattern, where bias grows as the date approaches. S3 must then still be roughly right, and E2 reports how far it is off.
5. **History:** simulate 6–12 past projects with the same vendor pool → `history/*.csv`, the training data for S2 and S3.
6. **Documents:** render promises and status updates into emails, transcripts and letters from about 40 templates, with variation:
   - explicit dates, relative dates ("three weeks from Monday"), vague ("end of next month");
   - conditional statements;
   - mentions by tag, PO line or description only;
   - threads; conflicting updates; irrelevant chatter.
   - Every document has a `SYNTHETIC` footer. Truth labels for each document go in `_truth/doc_labels.jsonl`.
   - *Optional:* an LLM paraphrase pass for natural language. If used, the post-check must confirm the labelled date and quote are still present, or the paraphrase is discarded.
7. **Event stream:** from `as_of`, simulate 8–12 weeks forward:
   - documents arriving;
   - stage completions (actual dates);
   - one "tool failure" event (the extractor API is down for one document) and one "missing document";
   - a planted dramatic event for the demo: a transformer slip plus correlated news from the same factory.
8. **Action catalog and bids:** generate offers with costs and effects from parameter ranges, each with a source document (e.g. "freight quote" email).

### 9.4 Public benchmarks file: `data/benchmarks/lead_times.yaml`
Schema per category:
```yaml
POWER_TRANSFORMER:
  fabrication_median_weeks: 128
  p90_over_p50: 1.35          # assumption unless a source gives a spread
  source_url: "https://www.powermag.com/transformers-in-2026-shortage-scramble-or-self-inflicted-crisis/"
  source_quote: "<copy exact sentence from page>"
  original_source: "Wood Mackenzie Q2 2025 survey (as reported)"
  accessed: 2026-11-29
  verified_by: "<name>"        # a person must open the page and confirm the number
  assumption: false
```
**Starting values from our research. ALL must be verified at source on Day 1 by Muskan or Antareep:**

| Category | Value found | Where we saw it | Status |
|---|---|---|---|
| Switchgear (general) | about 44 weeks average (Q2 2025) | POWER magazine, citing Wood Mackenzie | verify |
| Power transformer | about 128 weeks average | same | verify |
| Generator step-up transformer | 143–144 weeks | same | verify |
| Distribution transformer | about 30 weeks | Wood Mackenzie survey (secondary) | verify; find the source |
| Switchgear range | 45–90 weeks (Q1 2025) | SourceBlue data via secondary | verify |
| MV switchgear | 26–32 weeks standard; 50–80 weeks custom | secondary blog | verify; find the source |
| Switchgear "typical quote" | 52–80 weeks | Kaya Atlas page | cite Kaya |
| Generators, UPS, chillers, busway | **not yet researched** | — | **Day 1 research task** |

If no credible source is found for a category, the value is marked `assumption: true`, with the reasoning and the range used, and listed in the README as an assumption.

### 9.5 `docs/DATASET.md` (auto-generated plus hand-written)
Describes the generator, its parameters, the benchmark sources, what is synthetic, the truth/visible split and known simplifications. It is required by the data rule.

---

## 10. Evaluation plan

All evals run with `uv run ers-eval <name> --seeds 10000-10049`, on held-out seeds, and write plots and tables to `reports/`. These numbers go into the README, the deck and the video.

| ID | Question | Method | Pass bar | Owner |
|---|---|---|---|---|
| **E1 Calibration** | Are our ranges honest? | For held-out items and stages, the coverage of the 50/80/90% intervals plus a PIT histogram. Compare (a) the vendor promise taken as a point, (b) the uncalibrated model, (c) the conformal model. Also coverage of energization P80 over 50 projects. | Within ±3 pp of nominal for (c) | Antareep |
| **E2 Bias recovery** | Does S3 learn the truth? | Correlation of true `b_v` with posterior mean; label accuracy; error against number of observations; behaviour under the misspecified vendors | r ≥ 0.8 with ≥ 8 obs; label accuracy ≥ 85% | Antareep |
| **E3 Decision quality** | Do our actions save money? | On the true future, realized cost (delay + spend) of: B0 do nothing; B1 expedite the latest item (the tracker heuristic); B2 expedite the highest criticality index; ERS greedy; ERS MILP. Same budget. Report mean, median and P90. | ERS beats B0–B2 on mean and P90 | Antareep |
| **E4 Attribution sanity** | Is the Shapley split right? | Exact enumeration for n ≤ 8 versus the estimator; efficiency check; the CI-versus-Shapley counterexample | Within CI; Σφ within 1% | Antareep |
| **E5 Value of information** | Do we call the right vendors? | With a call budget of k per day: ERS EVOI ranking versus "call all late items" versus random. Realized cost after re-planning with the answers. | ERS lowest | Antareep |
| **E6 Extraction** | Is S1 accurate and honest? | On labelled documents: precision and recall of events; date accuracy by resolution type; link accuracy; **unverified-quote rate**; review-task rate | P ≥ 0.9, R ≥ 0.85, link ≥ 0.9, unverified = 0 | Preeti |
| **E7 Performance and cost** | How fast and cheap? | Per-tool p50/p95 latency; tokens and cost per document and per pipeline run, using the model prices in the README | Pipeline (excluding Shapley) < 10 s; cost reported | Preeti |
| **E8 Resilience** | Does it survive a restart? | Kill the replayer at a random event, restart, compare the final state with an uninterrupted run (same seed) | Identical state; 0 duplicate actions | Preeti |

---

## 11. Dashboard

Stack: React + Vite + TypeScript + Tailwind + Recharts (or ECharts for fan charts). It reads the FastAPI backend.

**The design language must say "probability", not just "status":** always show ranges, P(on time) and dollars, with a source icon on every number.

| Page | Content | Key interactions |
|---|---|---|
| **1. Energization** | Big numbers: P(on time), P50/P80 date, E[delay cost], CVaR90. A histogram or fan chart of T_E with the target line. The simulated-day timeline slider. An independent/correlated toggle. | Scrub through simulated days to watch the distribution move as events arrive |
| **2. Risk owners** | A Shapley $ bar chart (with CIs) beside the criticality index bars, so the contrast is visible | Click an item → page 3 |
| **3. Item** | Stage Gantt with P10–P90 bands; the **promise drift chart** (promised dates against when they were made, plus the fused belief band); the evidence list with highlighted source quotes; drivers from S2 | Click a quote → document viewer at the span |
| **4. Vendors** | A card per vendor: Integrity Score, label, bias posterior (density), revision momentum, number of observations; plain-English sentence | Sort by risk exposure |
| **5. Recovery** | Proposed plan: actions, cost, days gained, ΔE[L], P(beats runner-up); before/after P(on time); Approve/Reject buttons → approval queue | Approve → re-simulate → numbers update |
| **6. Chase list** | Today's calls ranked by EVOI, with question text and "why"; also "late but not worth calling" examples | Mark called → paste the answer → re-run |
| **7. Award** | Bids compared by price, E[delay], CVaR and total; P(best); reasons | Change λ (risk aversion) |
| **8. Review & Audit** | `ReviewTask` queue (ambiguous links, conflicts, low confidence); full audit log table | Resolve a review task (pick the correct item link) |

---

## 12. Amber integration via MCP

- **Servers:** `ers-extractor`, `ers-forecaster`, `ers-reliability`, `ers-simulator`, `ers-planner`, `ers-award`, and `ers-suite`, which exposes every tool plus:
  - `run_pipeline(project_id, new_documents?) -> Envelope[PipelineResult]`
  - `get_project_status(project_id) -> Envelope[StatusSummary]`
  - `list_review_tasks(project_id)`, `resolve_review_task(...)`, `approve_action(...)`
- **Library:** the official MCP Python SDK (`mcp` 2.x; its FastMCP API is now called `MCPServer`).
- **Transports:** stdio (Claude Desktop / Claude Code) and Streamable HTTP (remote callers such as Amber).
- **Tool descriptions** are written for an agent reader. Each says *when* to use the tool, its inputs, and that outputs include `confidence`, `needs_human` and `provenance`.
- **Standalone mode:** every specialist tool accepts inline data (full objects) so another agent can call it without our database. The suite tools accept a `project_id` that refers to our state store.
- **Demo stand-in for Amber:** register `ers-suite` in Claude Desktop or Claude Code (`.mcp.json`) and ask:
  1. "What's our probability of energizing Hall A on time, and what's driving the risk? Cite sources."
  2. "Vendor-C just emailed (paste). What changed?"
  3. "We have $300k. What should we do, and who should I call today?"

  Show Claude calling our tools, respecting `needs_human`, and citing sources.

---

## 13. Tech stack and repository layout

**Backend / ML:**
- Python 3.11+
- `uv` (env and lockfile)
- `pydantic` v2
- `numpy`, `scipy`, `pandas`
- `scikit-learn` (ridge / quantile comparison)
- `scipy.optimize.milp` (HiGHS) for the MILP; `highspy`/`pulp` only as a fallback
- `rapidfuzz`, `dateparser`
- `anthropic` (Claude SDK)
- `mcp` (MCP Python SDK)
- `fastapi` + `uvicorn`
- `sqlite3` (stdlib) or `sqlmodel`
- `pytest`, `hypothesis` (optional), `ruff`
- `matplotlib` (eval plots)
- *Stretch:* `faster-whisper` (STT), `ollama` client.

**Frontend:** Node 20+, React, Vite, TypeScript, Tailwind, Recharts/ECharts, TanStack Query.

**Packaging and run:**
- `uv sync`
- `uv run ers demo`, which generates a project, starts the API and MCP servers and runs the replayer. Optionally `docker compose up`.

```
kaya-ers/                       (repo root = D:\Hackathons\Kaya-2)
├─ plan.md                      # coding-agent build plan
├─ README.md
├─ pyproject.toml  uv.lock  .env.example  .gitignore  .mcp.json.example
├─ config/  settings.yaml  thresholds.yaml
├─ docs/    01_MASTER_DOCUMENT.md  02_PLAIN_LANGUAGE_GUIDE.md  DATASET.md  ARCHITECTURE.md
├─ schemas/                     # exported JSON Schemas
├─ data/
│  ├─ benchmarks/lead_times.yaml
│  ├─ templates/                # document templates
│  └─ generated/<project_id>/…  (gitignored except one demo seed)
├─ ers/
│  ├─ schema/                   # Pydantic models (§6)
│  ├─ common/                   # dist.py (ppf etc.), provenance.py, confidence.py, config.py, rng.py, io.py, errors.py
│  ├─ state/                    # sqlite repository, migrations, idempotency
│  ├─ audit/                    # audit logger
│  ├─ generator/                # world.py, schedule.py, promises.py, documents.py, catalog.py, cli.py
│  ├─ specialists/
│  │  ├─ extractor/   (prepass.py, llm.py, verify.py, link.py, service.py)
│  │  ├─ forecaster/  (model.py, conformal.py, orderby.py, service.py)
│  │  ├─ reliability/ (posterior.py, integrity.py, fuse.py, service.py)
│  │  ├─ simulator/   (graph.py, copula.py, engine.py, shapley.py, service.py)
│  │  ├─ planner/     (actions.py, greedy.py, milp.py, evoi.py, approvals.py, service.py)
│  │  └─ award/       (service.py)
│  ├─ pipeline/                 # run_pipeline, replayer
│  ├─ mcp_servers/              # one module per server + suite
│  ├─ api/                      # FastAPI app
│  └─ eval/                     # e1…e8, plots; ONLY place allowed to read _truth
├─ web/                         # React dashboard
├─ tests/                       # unit + integration
├─ reports/                     # eval outputs (plots, tables)
└─ scripts/                     # demo helpers
```

---

## 14. Implementation plan and timeline

### 14.1 Principles
1. **Vertical slice first.** By the end of Day 3 a crude end-to-end pipeline must run: generate → extract → reliability → forecast → simulate → dashboard shows P(on time). Depth comes after.
2. **Freeze the schema at noon on Day 1.** Muskan builds the UI against fixture JSON until the real API exists.
3. **Every component ships with tests and a definition of done** (§7).
4. **Feature freeze: end of Day 5 (4 Dec).** Days 6–7 are for evals, the deck, the video and fixes.
5. **Cut-line discipline** (§14.4): if behind, cut from the bottom, never the evals.

### 14.2 Day-by-day

| Day | Date | Antareep (maths/ML) | Preeti (backend/agents) | Muskan (frontend/data/story) | Checkpoint |
|---|---|---|---|---|---|
| D0 | Sun 29 Nov (evening) | Read docs; review §6–§7 | Repo scaffold, uv, CI lint/test, `.env.example` | Read docs; Vite app scaffold; check Devpost deadline time and time zone | Everyone has read §1–§8 |
| D1 | Mon 30 Nov | Generator truth model (durations, vendors, promises, history) with Muskan; `common/dist.py` | **Schema v1 (frozen 12:00)**, with Antareep; JSON Schema export; state store skeleton; audit logger; MCP hello-world server | Benchmarks research and verification (§9.4); document templates (≥ 25); dashboard shell + fixture JSON | Generator produces a full project folder; schema frozen |
| D2 | Tue 1 Dec | S2 forecaster + conformal; S3 posterior + PIS + fusion | S1 extractor: pre-pass, LLM structured output, quote verify, linking; E6 labels loader | Pages 1 (Energization) and 3 (Item) on fixtures; remaining templates (≥ 40) | S1–S3 return valid Envelopes |
| D3 | Wed 2 Dec | S4 simulator: graph, copula, forward pass, CI and cruciality; Shapley v1 | MCP servers for S1–S4; `run_pipeline`; FastAPI endpoints for pages 1–4 | Pages 2 (Risk owners) and 4 (Vendors); wire to the real API | **Integration 1: end-to-end vertical slice** |
| D4 | Thu 3 Dec | S5 greedy + MILP + out-of-sample check; approvals logic | Replayer with resume and idempotency; approvals API; audit page API; MCP for S5 | Pages 5 (Recovery + approvals) and 8 (Review & Audit); timeline slider | Approve → re-simulate works |
| D5 | Fri 4 Dec | S5 EVOI chase planner; S6 award; Shapley performance tuning | Claude Desktop/Code MCP demo; README draft; E7/E8 harness; error handling | Pages 6 (Chase) and 7 (Award); polish; deck outline + video storyboard | **Feature freeze 23:59** |
| D6 | Sat 5 Dec | Evals E1–E5 + plots; fix issues found | E6–E8 runs; cost/latency table; bug fixes; final README | Deck (8–10 slides) with eval plots; video script; dry-run recording | **Dress rehearsal 20:00**: full demo run-through |
| D7 | Sun 6 Dec | Final number checks in deck/README | Fresh-clone install test; tag release | Record the final video (by 14:00); edit; upload | **Submit with ≥ 4 h buffer before the deadline** |

### 14.3 Integration checkpoints (all three on a call, 30 min)
- **Daily stand-up, 10:00:** yesterday / today / blockers.
- **Daily integration, 21:00:**
  - each person merges teammates' branches into their own branch (not into `master`);
  - run `uv run pytest` and `uv run ers demo --seed 42`;
  - check the dashboard.
- **Ask Kaya mentors (office hours), Days 1–3:** questions in §19.2.

### 14.4 Cut line (cut from the bottom first)
1. ✅ **Must:** generator; S1 (no audio); S2 (with conformal); S3 (PIS + fusion); S4 (copula + CI + Shapley); S5 greedy + approvals; suite MCP; pages 1–5 and 8; E1, E2, E3, E6; video; deck.
2. **Should:** S5 MILP; S5 EVOI chase + page 6; per-specialist MCP servers; E4, E5, E7, E8; restart demo.
3. **Could:** S6 award + page 7; Claude Desktop "Amber" demo (do it if at all possible, it is a strong moment).
4. **Stretch:** audio transcripts (STT); offline local model for S1; LLM paraphrase of documents; docker compose.

---

## 15. Team: roles and detailed guidelines

### 15.1 Roles at a glance
| Person | Primary ownership | Secondary | Review partner |
|---|---|---|---|
| **Antareep** | Maths core: S2, S3, S4, S5, S6 maths; generator truth model; evals E1–E5; benchmark verification (with Muskan) | Schema co-owner; demo narrative for the maths | Preeti reviews his interfaces; Muskan reviews his plot readability |
| **Preeti** | Platform and agents: schema (co-owner), state, audit, S1 extractor, all MCP servers, pipeline/replayer, FastAPI, README, E6–E8 | Tool wiring for S6; Claude MCP demo | Antareep reviews S1 confidence logic |
| **Muskan** | Product surface and data realism: dashboard (all pages), document templates, generator schedule/structure, benchmarks research, deck, video | DATASET.md; UX copy | Preeti reviews API usage; Antareep reviews chart correctness |

### 15.2 Guidelines for Antareep (maths core)
- **Order of work:**
  1. `common/dist.py`: one `Dist` interface with `ppf`, `cdf`, `sample`, `mean`, `std`, `quantiles`, plus truncation.
  2. Generator truth model.
  3. S3 posterior. It's small and closed form; write the unit tests with hand-computed numbers first.
  4. S2 + conformal.
  5. S4 engine (vectorized), then copula, then Shapley.
  6. S5 greedy → MILP → EVOI.
  7. S6.
- **Testing rules:**
  - every formula in §7 gets a unit test with a small hand-checkable case;
  - Monte Carlo tests use fixed seeds and tolerance bands of 3×MCSE;
  - exact Shapley by enumeration for n ≤ 8 as the oracle;
  - the S3 posterior is checked against a brute-force grid posterior on a toy case.
- **Performance:**
  - vectorize over scenarios (numpy arrays of length N), and never loop over scenarios in Python;
  - precompute the topological order;
  - float32 for big arrays;
  - profile Shapley early (Day 3).
- **Interfaces:** take and return schema objects only; keep services pure, with no DB access inside maths functions. Preeti's service layer loads and saves.
- **Explainability:** every output needs a short `rationale` or `summary` string built from numbers (templates). Keep the templates in `ers/common/templates.py`.
- **Watch-outs:**
  - truncation for in-progress stages;
  - date ↔ day-offset conversions (one helper);
  - quantile crossing (sort quantiles after calibration);
  - copula loadings must satisfy Σλ² < 1.
- **Using Claude Code well:**
  - give it one specialist at a time, plus §6 and that specialist's §7 subsection;
  - ask for the tests first, then the implementation;
  - review the maths line by line against this document.

### 15.3 Guidelines for Preeti (platform and agents)
- **Order of work:**
  1. Repo scaffold + CI.
  2. Schema (with Antareep) + JSON export.
  3. State store + audit.
  4. MCP hello-world.
  5. S1 extractor.
  6. MCP servers for each specialist (thin wrappers).
  7. `run_pipeline` + replayer (resume, idempotency).
  8. FastAPI for the dashboard.
  9. README + E6–E8 + cost table.
- **S1 rules:**
  - structured output via the Anthropic SDK `messages.parse` with Pydantic models;
  - verify every quote programmatically;
  - never pass LLM free text downstream;
  - log tokens and cost per call (from `response.usage`).
- **MCP rules:**
  - one tool = one service function;
  - descriptive tool docstrings (when to use, inputs, outputs, `needs_human` meaning);
  - errors return an `Envelope` with `needs_human = true` and a warning; never crash the server.
- **State rules:**
  - every write goes through the repository layer;
  - every external effect (approval, commit) takes an idempotency key;
  - the replayer checkpoints after each event.
- **API rules:** endpoints mirror the dashboard pages (§11); return schema objects; CORS for localhost.
- **Watch-outs:**
  - Windows paths (use `pathlib`);
  - SQLite concurrency (one writer; the API uses a separate read connection);
  - never log the API key;
  - keep `.env` out of git.
- **Using Claude Code well:** give it §6, §8 and the relevant §7 subsection; ask it to generate the tool descriptions and then hand-edit them for clarity.

### 15.4 Guidelines for Muskan (product and data realism)
- **Order of work:**
  1. Devpost deadline check.
  2. Benchmark verification (open every URL, copy the exact quote, fill the YAML).
  3. Research generator, UPS, chiller and busway lead times from credible public sources.
  4. Document templates: realistic vendor-email tone, mixing explicit, relative and vague dates, tags versus descriptions, threads.
  5. Dashboard shell on fixtures.
  6. Pages 1–8 in order of the cut line.
  7. Deck.
  8. Video.
- **Template rules:**
  - synthetic names only: "Vendor-C (synthetic)", "pm@site-7.synthetic";
  - no model numbers;
  - every template has slots the generator fills, plus a truth label;
  - include 10% "irrelevant chatter" emails and 10% conflicting updates.
- **Dashboard rules:**
  - every number has a source affordance (icon → provenance popover);
  - show ranges, not single dates;
  - use colour sparingly (one accent for risk);
  - it must look good on a 1080p screen recording.
- **Deck and video:** follow §16; the eval plots are the "proof" slides; rehearse timings.
- **Using Claude Code well:** give it §11 and the JSON Schemas in `schemas/`. Build each page against fixtures first, then swap in the API.

### 15.5 Collaboration rules
- **Git:**
  - `master` holds only the frozen docs and is untouched until the final merge;
  - one branch per person (`antareep`, `preeti`, `muskan`); each person pushes only their own tasks to their own branch;
  - to use a teammate's work, merge their branch into yours (`git merge origin/<name>`); never push to someone else's branch;
  - at the end, compare the branches part by part (tests and evals decide) and merge the best version of each part into `master`;
  - commit messages `T<id>: <summary>`, imperative mood.
- **Definition of done** for any task: tests pass, ruff clean, schema-conformant, provenance present, no hard-coded outputs, docs updated if behaviour changed.
- **Communication:** blockers posted immediately in the team chat, with what was tried. Decisions recorded in §19.
- **Secrets:** each person keeps their own `.env`. If anyone shares an API key, share it privately, never in the repo.

---

## 16. Demo video, pitch deck, README

### 16.1 Demo video (≤ 5:00), storyboard
| Time | Scene | On screen | Voice-over gist |
|---|---|---|---|
| 0:00–0:25 | Hook | Energization chart; "$/day" range with source | "On a data center, the day power turns on is the day revenue starts. A few dozen pieces of equipment decide that day, and the dates come from vendor promises." |
| 0:25–0:50 | The gap | Kaya's loop diagram (§3.5) | "Kaya already hears every promise. Nobody tells Amber which ones to believe, what they cost, or what to do." |
| 0:50–1:20 | Baseline | Page 1: P(on time) 52%, P80 date, E[cost] | "Here's a synthetic 2-hall campus with 44 long-lead items. A 52% chance of energizing on time." |
| 1:20–2:05 | Event | New email arrives → S1 extracts (quote highlighted, linked to TX-A-01) → S3: Vendor-C runs 18% late → fused belief worse than the email → S4: P(on time) drops to 31%; copula toggle shows the factory-correlated risk | Every hand-off is visible |
| 2:05–2:40 | Who owns the risk | Page 2: Shapley $ vs criticality index; the "100% critical but $40k" contrast | "Being on the critical path isn't the same as owning the risk." |
| 2:40–3:25 | What to do | Page 5: plan within $300k → approve → P(on time) back to 68%; P(beats runner-up) 86% | Human approval, audit entry |
| 3:25–3:50 | Whom to call | Page 6: top 3 calls by EVOI; "late but not worth calling" | "Ask a question only if the answer could change what you do." |
| 3:50–4:20 | Amber | Claude Desktop calls the `ers-suite` tools and answers with sources | "Built as MCP servers: Amber can call each specialist directly." |
| 4:20–4:50 | Proof | E1 calibration plot; E2 bias recovery; E3 cost against baselines; restart clip | "Honest ranges, learned vendor bias, better decisions, proven on projects the model has never seen." |
| 4:50–5:00 | Close | Suite map + team | One line: the pitch line from §1 |

**Recording tips:** 1080p, a pre-generated seed (generated live before recording, not cached), large fonts, rehearse twice, keep a backup take.

### 16.2 Pitch deck (10 slides)
1. Title and one-line pitch.
2. The problem: energization, long-lead items, $/day (cited).
3. What Kaya has, and the gap (§3.4 table).
4. Our suite: six specialists and the loop (§3.5 diagram).
5. The maths on one slide: the objective function (§5.1), with the five building blocks.
6. Vendor promises as forecasts: Integrity Score and the promise drift chart.
7. Risk you can split and act on: Shapley vs criticality, recovery plan, EVOI calls.
8. Proof: E1/E2/E3 plots and E6 numbers.
9. Built for Amber: MCP, provenance, confidence/hand-off, cost/latency table, rule compliance checklist.
10. Roadmap (Round 2) and team.

### 16.3 README outline
1. What it is (3 lines) and a demo GIF.
2. Quickstart: `uv sync`, set `ANTHROPIC_API_KEY`, `uv run ers demo --seed 42`, open the dashboard URL.
3. Connect as an MCP server (Claude Desktop / Claude Code config snippet).
4. The six specialists: tools, inputs, outputs (link to `schemas/`).
5. **Models, cost and latency per run** (table from E7).
6. Data: what's synthetic, the benchmark sources, link to `docs/DATASET.md`.
7. Evaluation results (E1–E8 summary with plots).
8. Rule compliance checklist (§2.3–2.4).
9. Assumptions and limitations (honest list).
10. Team.

---

## 17. Risks and mitigations

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Judges value suite breadth (bid leveling, compliance) over depth | Medium | High | Coverage map; S6 bridges to bid leveling; PIS positioned as the delivery-trust part of vendor pre-qualification; argue depth with evals |
| Maths bug produces wrong numbers on screen | Medium | High | Oracle tests (exact Shapley, grid posterior); eval plots; Antareep reviews every formula |
| Synthetic data looks fake or circular ("you generated it, so of course you fit it") | Medium | High | Deliberate misspecification (truth ≠ model); held-out seeds; benchmarks from real sources; say so openly |
| Shapley or EVOI too slow | Medium | Medium | Common random numbers, antithetic permutations, top-k restriction, fallback sizes |
| LLM extraction mistakes | Medium | Medium | Quote verification, deterministic linking, review queue, E6 measured |
| Integration crunch | High | High | Vertical slice by D3; fixtures; daily 21:00 integration |
| Scope creep | High | High | Cut line §14.4; feature freeze D5 |
| Deadline time-zone surprise | Low | Fatal | Check on D0; submit with ≥ 4 h buffer |
| Real-world terms misused (e.g. commissioning levels) | Low | Medium | Glossary; ask mentors; keep claims modest |
| API cost or rate limits | Low | Low | Few LLM calls (S1 only); cost logged; optional Haiku |

---

## 18. Research references

### 18.1 Forecasting and calibration
- Romano, Patterson, Candès (2019). *Conformalized Quantile Regression.* arXiv:1905.03222. Finite-sample coverage guarantee under exchangeability. (Our S2 calibration.)
- *Conformal Predictive Distributions for Order Fulfillment Time Forecasting.* arXiv:2505.17340. Split and Mondrian conformal predictive systems on delivery deviation from promise dates. (Supports the per-category Mondrian design.)
- *Uncertainty-Aware Delivery Delay Duration Prediction via Multi-Task Deep Learning.* arXiv:2602.20271. CQR on delivery delays; notes plain quantile regression under-covers.
- Flyvbjerg (2006). *From Nobel Prize to Project Management: Getting Risks Right.* Project Management Journal. Reference class forecasting, the outside view. (Our S2/S3 fusion.)

### 18.2 Forecast evolution and vendor promises
- Heath & Jackson (1994). *Modeling the evolution of demand forecasts…* IIE Transactions 26(3). The martingale model of forecast evolution (MMFE). Graves et al. (1986) is the earlier origin.
- *A hierarchical Bayesian model for payment delay…* Int. J. Production Research (2025). Supplier-specific delay effects with hierarchical pooling. (Supports partial pooling in S3.)
- Foster & Stine. *Threshold Martingales and the Evolution of Forecasts.* arXiv:2105.06834. Martingale tests on forecast distributions.

### 18.3 Schedule risk, attribution, optimization
- Vanhoucke et al.: schedule risk analysis metrics (criticality, cruciality, SSI); Ballesteros-Pérez et al. (2019) compare them. Known flaw: a short task can have CI = 100%.
- Gonçalves-Dosantos, García-Jurado, Costa. *Sharing delay costs in stochastic scheduling problems with delays.* 4OR (2020); arXiv:2401.17337. A Shapley rule for stochastic projects with a Monte Carlo estimator. (Our S4 attribution.)
- Meta `facebookresearch/shapcpm`: Shapley values in CPM networks (deterministic). Reference only.
- van Dorp & Duffey (1999). Statistical dependence in risk analysis for project networks; ignoring correlation underestimates uncertainty. GAO Schedule Assessment Guide on correlation. (Our S4 copula.)
- Natarajan et al. *Distributionally robust project crashing.* Also *Optimal crashing of an activity network with disruptions* (SAA, stochastic MIP). (Our S5 MILP.)
- Simchi-Levi et al. (2014, 2015) Time-to-Recover / Time-to-Survive risk exposure index; Gao, Simchi-Levi, Teo, Yan (2019) *Operations Research* 67(3). Industrial precedent (Ford) for ranking weak links by impact.
- Value of information / preposterior analysis: Raiffa & Schlaifer (1961), *Applied Statistical Decision Theory*. (Our S5 chase planner.)

### 18.4 Domain and Kaya sources
- Kaya: usekaya.ai (home, /products/amber, /products/ofci, /products/supply-chain, /products/last-mile, /products/atlas, /products/voice-agent, /industries/datacenter, case studies: Suffolk, Turner).
- PR Newswire (Dec 2025): CTO hire. Construction Briefing (Feb 2025). OSU Alumni Magazine (Mar 2026). Bluebeam blog (Dec 2025). DataDrivenAEC tool page.
- Lead times: POWER magazine "Transformers in 2026…" (Wood Mackenzie figures); Giga Energy, DC Atlas, Blackforge guides (secondary, to verify).
- Delay cost: Marsh "Data Center Energy Risk Management"; OpenSpace blog (vendor model); press on tenant penalties.
- Long-lead equipment schedule risk (prior art to read on Day 1): Zenodo record 20965743, *Aligning Long-Lead Equipment Delivery with Project Schedules* (2026 working paper). Preprints.org concept paper, *Schedule Risk Analysis for Long-Lead Transmission Equipment Procurement*. **Our difference:** vendor-promise learning, value-of-information chasing, Shapley attribution, budgeted optimization, conformal calibration, MCP-callable suite.

---

## 19. Decision log and open questions

### 19.1 Decisions
| Date | Decision | Why |
|---|---|---|
| 29 Nov | Track 03, Students division | Depth plus maths; fits the team's skills |
| 29 Nov | Problem: energization risk from long-lead equipment, built around vendor promises | Kaya's core market; the gap is in their own data loop |
| 29 Nov | Six specialists (S1–S6), MCP-first, one shared probabilistic schema | Track 03 rules; standalone and composable |
| 29 Nov | Only S1 uses an LLM; maths everywhere else | Correctness, cost, offline capability, "no fabrication" |
| 29 Nov | Synthetic world with hidden truth plus real cited benchmarks | Rules forbid client data; enables honest evaluation |
| 29 Nov | Working name "Energization Risk Suite"; final name TBD | Team choice |
| 30 Nov | Schema additions beyond §6: `provenance` on `ItemRisk`, `ProposedAction`, `ChaseItem` (rule 2 requires it); `PromiseEvent.doc_id`, `event_type` (PROMISE/STATUS), `date_text`; `Document.thread_id`; `Activity.hall`; `Project.is_synthetic`; `ItemBelief.confidence`; `EnergizationRisk.plan_delay_cost`, `seed`; `VendorReliability.bias_sd`, `p_optimistic`, `p_padded`, `posterior`; `RecoveryPlan.total_cost`, `solver_status`, `greedy_action_ids`, `oos_scenarios`; `Bid.quoted_at` | Needed by the specialists' maths and by provenance rules; all additive |
| 30 Nov | Python pinned to 3.12 (`.python-version`); all models `extra="forbid"` | Wheel availability; producer/consumer lock-step |
| 30 Nov | Generator padder bias moved from ≈ −0.05 to U(−0.12, −0.08) | At b = −0.05 with τ_tol = 0.05, P(b < −τ_tol) cannot reach 0.8, so the PADDED label was unreachable by construction |
| 30 Nov | S3 κ0 estimated by empirical Bayes (method of moments across vendors, clipped to [1, 2000]); config default 4 only when < 4 vendors qualify | §7.3 allows "fit by marginal likelihood, or default 4"; κ0 = 4 is a near-flat prior in units of horizon days |
| 30 Nov | S2 `c_calib` uses 80% coverage on the held-out **test** projects (calibration-fold coverage is ≈ 0.80 by construction); ridge solved in closed form (category intercepts unpenalized) instead of sklearn; generator items expose `factory_id`/`ship_region` (the PO's ship-from) | More honest confidence; one less dependency path; the shipping forecast and the copula's factory factor need the factory |
| 30 Nov | S5: runner-up = best *different* plan (other solver, do-nothing, drop one, or add one action that changes the delay outcome); `p_beats_runner_up` stays the paired scenario win rate, but `c_robust` and the close-call flag use P(expected advantage > 0) from the paired differences | An action with a fixed fee loses in every on-time scenario, so a scenario win rate under-rates insurance-like actions; a "plan + pure cost" runner-up made the win rate trivially 100% |
| 30 Nov | S5 EVOI: simulated answers re-weight the shared scenarios by the vendor-promise likelihood (Bayes on the common scenario set) and re-optimize over the menu {A0, A0 ± one action, ∅}; per-answer gain Σ w (cost(A0) − cost(A_r)) | Exact preposterior analysis under common random numbers; 16 answers × 15 items in ~2 s instead of 240 greedy runs |
| 30 Nov | S5 MILP: temporary-power rental is evaluated at the no-action schedule inside the MILP (exactly out of sample); stages before an anchored (promised) milestone are kept as metadata so expedite/air freight still act on it | Keeps the MILP linear without letting it delay activities to save rental |
| 30 Nov | Generator: the package out to bid is an N+1 campus main transformer (was hall chillers/UPS) | With 128-week transformers, hall equipment arrives ~2 years before it matters, so the award could only ever be decided on price; a transformer bid is where vendor reliability changes the decision |
| 30 Nov | S1: relative and vague date phrases are re-resolved by deterministic rules (end of month → last business day, mid-month → 15th, "N weeks from next Monday", ...); the LLM's ISO date is used only when no rule applies. The LLM output model `LLMExtractionBatch` lives in `ers/specialists/extractor/llm.py`, not the shared schema; Claude calls use `beta.messages.parse` with server-side refusal fallbacks (`fallbacks: "default"`) on models that support them | Date arithmetic is not left to the model; the LLM contract is internal to S1 |
| 30 Nov | **No paid APIs.** S1's default backend is local and free: a small open-weight model served by Ollama on the team's own machine (default `qwen2.5:3b`, fits a 4 GB GPU), falling back to a no-model rule extractor when Ollama is not running. The Claude backend stays in the code as an opt-in (`ERS_LLM_BACKEND=anthropic`) only | Team decision: no paid API usage; also makes the "private / offline deployment" claim real (§8.7). The rule extractor is tuned to generic vendor phrasing and scores near 100% on template-rendered documents, so E6 reports it as an upper-bound baseline, not as evidence on free text |
| 30 Nov | Generator: the N+1 transformer out to bid is a standard-spec unit; expedite quotes always include open main transformers; temporary power is one campus-wide offer (list form of `activities`/`reattach`) | With a heavy-spec N+1 unit the open package swamped every other risk and no catalog action touched the risky items, so the planner always (correctly) chose nothing; per-hall temporary power could never pay off because energization needs all halls |
| 30 Nov | MCP on `mcp` 2.3 (`MCPServer`, the renamed FastMCP). Specialist tools take inline objects plus a `history_ref` path for training history; `ers-suite` adds project tools beyond §12: `get_latest_run`, `ingest_document` ("what changed?" diff), `recommend_for_project`, `what_if_for_project`, `vendor_report`, `award_for_project` | Installed SDK is v2; the three Amber prompts each map to one project tool |
| 1 Dec | Dashboard API: every response is an Envelope (so every number on screen has a provenance popover); each run also stores a `snapshots` entity with the energization-date histogram from the same samples, which feeds the timeline slider; derived views (beliefs, Gantt bands, independent mode, award) are cached per run id. Project operations shared by the API and `ers-suite` live in `ers/pipeline/project.py`. TypeScript types are generated from serialization-mode schemas (`ers schema export --mode serialization --ts-compat`); the committed `schemas/` stay in validation mode | Run ids hash all inputs, so a cached view is never stale; output types must have defaulted fields present |
| 1 Dec | Review queue hygiene: an `EXTRACTION_FAILED` task closes itself (resolver `pipeline`) when the retry succeeds; resolving an `AMBIGUOUS_LINK` with an item relinks the event (HUMAN provenance) and the run hash covers event contents; the chase list shows only calls with EVOI ≥ $1k and lists the rest as "not worth a call" | The queue should only hold what still needs a person; a $0 call is not a call |
| 1 Dec | Evaluation harness: held-out worlds are generated into `data/eval/worlds/` (seeds 10000+); E3/E5 score plans on the TRUE future rebuilt from `_truth/` (true remaining durations, realised activity durations, true action outcomes applied through the planner's own effect code; reproduces the generator's realised energization exactly). E3 baselines follow §10 literally (B1/B2 expedite a single item) plus B3 "spend the whole budget"; E4 adds stress networks (8 interacting items) because in the generated projects the cost sits in one or two items, which makes exact-vs-estimator comparisons near-trivial; E7/E8 use 3/5 worlds; workers default to 3 (7 GB machine) | The pass bars must be tested where they can fail; the planner is never scored on its own model |
| 1 Dec | Chase ranking breaks EVOI ties (often all ≈ $0) by Shapley cost: with no answer expected to change the plan, ask about the biggest risk owner first | E5 found the old alphabetical tie-break called about harmless items while the transformer that owned the risk went unasked |
| 1 Dec | `ers demo --seed N` regenerates the world, fits S2/S3 in-process on its history and runs into its own store `state/demo_<N>.db` (wiped first), then serves the API and starts Vite; `--weeks K` replays K weeks for the timeline. `ers lint-data` checks the data rules mechanically ((synthetic) labels, footers, `.example` e-mail, a denylist of real manufacturer names, benchmark source or `assumption: true`; unverified sources warn) | The demo must show a live run on a fresh world (§8.4), and the data rules should fail a build, not rely on memory |
| 1 Dec | The state store serializes every read on its shared SQLite connection (same lock as writes; eager fetch), and `init_project` re-checks inside its transaction | Under parallel dashboard requests an unlocked read could fail or return nothing; `ensure()` then re-initialized an existing project and rolled it back to its first run |
| 8 Dec | Product name: **FirstPower**, with "Energization Risk Suite (ERS)" kept as the subtitle and as the engine name (`ers` package, CLI, `ers-*` MCP servers, eval plot labels) | Team choice; the name says what the suite protects (the day permanent power comes on) without a code-wide rename |

### 19.2 Questions for Kaya mentors (office hours)
1. In your customers' projects, what do teams call the energization milestone (utility energization, permanent power, IST complete)? Which one drives the money?
2. What does your voice agent capture from a supplier call today: dates only, or stage/status too? Which format would you want our extractor to consume?
3. Is delay cost per day something your customers will state, or should we estimate it?
4. Are recovery actions (expedite fees, air freight, alternate sourcing) logged anywhere in your platform?
5. Do judges prefer one combined MCP server or one per specialist?
6. Any preference on demo format (live MCP calls versus dashboard)?

### 19.3 Open items
- Final product name.
- Exact submission deadline time and time zone.
- Whether to build the S1 offline/local model stretch.

---

## Appendix A: glossary

| Term | Meaning |
|---|---|
| **Amber** | Kaya's orchestrating AI agent; calls specialists like ours |
| **Energization** | When permanent power is available to the hall or building; here, the milestone that starts revenue |
| **Long-lead item** | Equipment with a lead time of months to years (switchgear, transformers, generators, UPS, chillers) |
| **OFCI / OFE** | Owner-furnished, contractor-installed equipment: bought by the owner, installed by the GC |
| **GC** | General contractor |
| **P&D log** | Procurement and delivery log: the tracker of every item's status |
| **PO / PO line** | Purchase order; one line per item or item group |
| **Submittal** | Vendor documents (shop drawings, data sheets) sent for approval before fabrication |
| **Release for fabrication** | Approval to start building the equipment |
| **FAT** | Factory acceptance test: the buyer witnesses tests at the factory (commissioning Level 1) |
| **ROJ** | Required on jobsite: the date the item must arrive |
| **Commissioning L1–L5** | Data center practice: L1 factory test, L2 site inspection, L3 start-up, L4 functional test, L5 integrated systems test (IST) |
| **IST** | Integrated systems test: the whole power and cooling system tested together |
| **SLD** | Single-line diagram: the electrical drawing showing the power path |
| **Critical path** | The chain of tasks that determines the finish date |
| **Monte Carlo** | Estimating outcomes by simulating many random scenarios |
| **Distribution / quantile (P50, P80, P90)** | The range of possible values; P80 = the value not exceeded 80% of the time |
| **Lognormal** | A right-skewed distribution: most outcomes near typical, a long tail of very late ones |
| **Calibration** | The stated probabilities match observed frequencies (80% intervals contain the truth 80% of the time) |
| **Conformal prediction** | A method that adjusts intervals on held-out data so their coverage is guaranteed under mild assumptions |
| **Bayesian posterior** | Updated belief after seeing data, combining the prior and the evidence |
| **Conjugate prior** | A prior that makes the posterior closed form (fast exact updates) |
| **Partial pooling** | Estimates for small groups are pulled toward the group average, in proportion to how little data they have |
| **Martingale (forecast)** | A forecast whose future revisions are unpredictable, i.e. honest and unbiased |
| **Promise Integrity Score** | Our probability that a vendor's promises are unbiased within ±5% of the horizon |
| **Copula** | A way to make random variables correlated while keeping each one's own distribution |
| **CVaR90** | Average cost in the worst 10% of scenarios |
| **Criticality index** | Fraction of scenarios where a task is on the critical path |
| **Shapley value** | The fair split of a total among players, averaging each player's marginal contribution over all orders |
| **EVOI** | Expected value of (sample) information: how much a question's answer is expected to improve decisions |
| **SAA / MILP** | Sample average approximation: optimize over sampled scenarios; mixed-integer linear program |
| **Optimizer's curse** | Choosing the best on noisy estimates overstates its value. Fix: evaluate on fresh scenarios |
| **MCP** | Model Context Protocol: the standard way AI agents call external tools/servers |
| **Provenance** | Where a fact came from (document, line, row, URL) |
| **Idempotency** | Doing an operation twice has the same effect as once |
| **Common random numbers** | Using the same random scenarios to compare options, so differences reflect the options, not the noise |

## Appendix B: notation

| Symbol | Meaning |
|---|---|
| `D` | Target energization date |
| `c` | Delay cost per day (USD) |
| `B` | Recovery budget (USD) |
| `T_E` | Energization date (random) |
| `L` | Delay cost `= c·max(0, T_E − D)` |
| `X` | Random vector of remaining durations |
| `G` | Project dependency graph |
| `h` | Promise horizon (days between the promise and the promised date) |
| `e` | Slip (actual − promised), days |
| `b_v`, `σ_v` | Vendor v's bias (fraction of horizon) and noise scale |
| `PIS_v` | Promise Integrity Score of vendor v |
| `λ` | Copula factor loading, or risk-aversion weight in S6 (context makes clear) |
| `φ_i` | Shapley share of expected delay cost owned by item i |
| `CI_i` | Criticality index of item i |
| `N`, `K`, `M`, `R` | Scenario counts (simulation, MILP), Shapley permutations, EVOI answer samples |
