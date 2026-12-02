# ERS evaluation results

Held-out synthetic worlds (seeds 10000+), hidden truth used only by the eval harness. Per-eval details: `reports/eN/table.md`.

| Eval | Pass bar | Result |
|---|---|---|
| E1 Calibration | **PASS** | Stage intervals (conformal) cover 50% / 80% / 91% at nominal 50/80/90 (uncalibrated 78% at 80); vendor promises are hit exactly 2% of the time; 80% of projects energize by ERS's P80 date. |
| E2 Bias recovery | **PASS** | Vendor bias recovered with r = 0.997 (≥ 8 obs); labels 96% correct (strict), 99% when decisive. |
| E3 Decision quality | **PASS** | On the true future ERS cuts mean realized cost from $20.76M (do nothing) and $18.24M (best heuristic) to $16.48M; P90 $59.88M vs $69.77M. |
| E4 Attribution sanity | **PASS** | Shapley estimator vs exact: 96% of exact values inside the 95% CI on stress networks, efficiency error 6e-16; top item by criticality ≠ top by cost in 35% of projects. |
| E5 Value of information | **PASS** | With 3 calls, EVOI calls lead to $16.13M mean realized cost vs $16.13M (call the latest: a tie) and $16.45M (random); no calls $16.48M. |
| E6 Extraction | **PASS** | Extraction P 1.00 / R 1.00 / link 1.00, unverified quotes 0% (template text: an upper bound). |
| E7 Performance and cost | **PASS** | Full pipeline 7.9 s (4.9 s without Shapley), unchanged re-run 0.06 s; LLM cost $0. |
| E8 Resilience | **PASS** | 5/5 crash-and-restart replays end in the identical state; 0 duplicate actions. |
