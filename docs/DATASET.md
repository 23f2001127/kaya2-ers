# Dataset: how the synthetic worlds are built

Kaya's rules forbid confidential client data, and no public dataset of vendor promise histories exists.
FirstPower therefore runs on **synthetic project worlds** produced by a seeded generator (`uv run ers generate --seed S`).
Each world has a *visible* part (what a project team would have) and a *hidden truth* (`_truth/`) that only the
evaluation harness may read. Market-level numbers come from cited public sources (`data/benchmarks/lead_times.yaml`).

## What is synthetic

Everything except the benchmark lead times:

- vendors are `Vendor-A (synthetic)` … `Vendor-O (synthetic)`; contacts are role labels such as
  `Sales Rep A1 (synthetic)`; e-mail domains use the reserved `.example` TLD;
- item descriptions are generic specs ("2.5 MW 4.16 kV diesel standby generator"), never model numbers;
- every document ends with `-- SYNTHETIC DOCUMENT FOR HACKATHON DEMO --`;
- prices, delay cost per day and recovery budget are stated assumptions (below).

## Public benchmarks (market medians, order → on site)

| Category | Median | Spread (P90/P50) | Source | Status |
|---|---|---|---|---|
| Power transformer | 128 wk | 1.30 (assumed) | POWER, citing Wood Mackenzie Q2 2025 | quote fetched; human check pending |
| MV switchgear (data-center class) | 66 wk (range 52–84) | 1.27 | Giga Energy, contractor quotes; 44-wk average in POWER | quote fetched; human check pending |
| LV switchboard | 52 wk | 1.30 (assumed) | Giga Energy | quote fetched; human check pending |
| Unit-substation transformer | 40 wk | 1.35 (assumed) | Giga Energy (three-phase padmount, data-center class) | mapped category; human check pending |
| Generator (1.25–3.25 MW standby diesel) | 60 wk (range 52–70) | 1.16 | Global Power Supply, 2026 lead-time page | quote fetched; human check pending |
| UPS | 56 wk | 1.30 | Linesight: "often exceed a year" | **assumption** (lower bound only) |
| Chiller | 56 wk | 1.30 | Linesight: "often exceed a year" | **assumption** (lower bound only) |
| Busway | 30 wk | 1.35 | none found | **assumption** |

A range "a to b weeks" is read as P10–P90: median = √(a·b). Exact quotes and URLs are in the YAML.
Stage structure inside the lead time (submittal prep 21 d, review 14 d, FAT 2–7 d, shipping 7–35 d by region) is an
assumption; fabrication takes the remainder.

## The generative model (hidden truth)

1. **Vendors** (8–15): each serves 1–3 categories from 1–2 factories in a region (domestic, transatlantic,
   transpacific). Promise bias `b_v ~ N(0.10, 0.08²)` with one forced honest vendor (|b| < 0.02), one strong optimist
   (b ≈ 0.25) and one padder (b ≈ −0.10); noise `σ_v ~ U(0.6, 1.6)`; 20% are **late-revealing** (bias grows as the
   date approaches: deliberate misspecification of S3's model); 1–2 vendors are new, with very little history.
2. **Durations**: per category, fabrication is lognormal around the benchmark median with centred feature effects
   (custom design ×U(1.2,1.4), voltage class ×U(1.1,1.3) per level, rating ×U(1.02,1.10) per bucket, quantity),
   a market-tightness random walk by order quarter, and a manufacturer effect `u_m ~ N(0, 0.1²)`.
   Shocks are correlated through a Gaussian copula with factory, commodity (GOES, copper, engines, electronics, HVAC)
   and logistics factors per half-year. **True loadings are drawn ±0.1 around the engine's defaults**, so truth and
   model share structure but not parameters. Submittal review loops with probability 0.2.
3. **Promises**: vendors restate milestone dates (submittals, FAT, delivery) every 14–42 days. Each promise solves
   `A − p = b·h + σ·√h·ε` (the inverse of S3's slip model). After a news shock, the vendor's statements follow the new
   reality; before it they reflect the old one.
4. **History**: 6–12 past projects, ~300–420 completed orders per category (`history/orders.csv`) and their full
   promise sequences (`history/promises.csv`), plus resolved promises from the live project's own past.
5. **Live project**: 1–3 halls plus campus main transformers, 30–60 long-lead items in packages (one vendor + PO per
   hall × category). One package is still out to bid (for S6): an N+1 main transformer for the campus substation, whose lead time competes with the energization date. Schedule graph: construction readiness → install per
   item → Level 2–5 commissioning per hall; Level 3 also waits for the campus substation, which waits for the main
   transformers and the utility. The target date `D` is set so the baseline P(on time) is 35–70%.
6. **Documents**: statements are rendered from 50 Jinja templates (`data/templates/templates.yaml`) into e-mails,
   call transcripts with `[mm:ss]` stamps and vendor letters. Variation: explicit / relative / vague dates; reference
   by tag, PO line or (unique) description; thread replies that say "the unit"; conditional promises; retractions;
   conflicting updates from two contacts; status reports; chatter with non-commitment dates. Each truth label's
   quote is asserted to be an exact substring of its document.
7. **Event stream** (8–12 weeks after `as_of`): documents arriving, stage completions, one simulated extractor
   outage, one missing update, and a planted story: the campus transformer's factory slips, then a second item from
   the same factory slips within 10 days.
8. **Catalog**: expedite (always including the open main transformers), air-freight, alternate-source, resequencing
   and one campus-wide temporary-power offer (energization needs every hall), each with a source e-mail quoting its cost; 2–4 bids for the open package. Hidden: whether each expedite would succeed, each
   alternative's true durations, each bid's true lead time.

## Visible vs hidden

| Visible (engine reads) | Hidden `_truth/` (evals only) |
|---|---|
| `project.json`, `vendors.json`, `factories.json`, `items.json` (stage status at `as_of`), `activities.json`, `pos.csv` | true vendor bias/noise/archetype, true feature effects and loadings |
| `history/orders.csv`, `history/promises.csv` | true future dates of every stage, activity realisations, energization date |
| `documents/` (≤ `as_of`), `events/` (future, gated by the replayer), `catalog/` | document labels for E6, live promise truth, action/bid outcomes, the planted story |

Loaders call `ers.common.io.guard_path`, which raises `TruthAccessError` for `_truth/` unless the caller is the eval
harness (or a test). Evaluations run on held-out seeds ≥ 10 000.

## Assumptions (also listed in the README)

- delay cost per day `c ~ U(150k, 400k)` USD; recovery budget `B = c × U(15, 30)` days;
- unit prices by category (`ers/generator/model.py`);
- install and commissioning durations; utility date near the main transformer's planned arrival;
- stage structure inside the benchmark lead time.

## Known simplifications

- one manufacturer per vendor (manufacturer effect = vendor effect);
- factory shocks are per half-year, not continuous in time;
- the planted shock and late-revealing vendors are the only non-stationary behaviour;
- documents are template-rendered (no LLM paraphrase pass in the default build).
