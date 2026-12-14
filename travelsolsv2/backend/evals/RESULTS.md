# Evaluation results

Generated 2026-12-12T13:43:11+00:00 by `python -m evals.run_all` (from `travelsolsv2/backend`). Do not edit by hand.

## Policy decisions: engine vs naive baseline

46 hand-labelled booking scenarios (19 compliant, 14 approval required, 13 non-compliant), evaluated offline against the seed policies CP-001 to CP-003 with a fixed date (2026-06-22). Labels come from the written rules (README, `corporate_policies_reference.txt`, seed policy values), not from engine output; the rules and cases are in `evals/policy_cases.json`.

| System | Final decision correct | Decision errors | Check statuses correct | Unsafe passes | Missed violations | False blocks |
|---|---|---|---|---|---|---|
| Deterministic engine (`resolve_booking_policy` + `evaluate_policy_checks`) | 44/46 (95.7%) | 2 | 402/405 (99.3%) | 1 | 0 | 0 |
| Naive baseline (grade tier + one fare cap) | 22/46 (47.8%) | 24 | 356/405 (87.9%) | 16 | 6 | 8 |

Unsafe pass = the system says Compliant (book with no approval) when the label needs approval or is a violation. Missed violation = the label is Non-compliant but the system did not block it. False block = the system says Non-compliant when the label does not.

Naive baseline (written for this comparison, not an earlier version of the app): the cabin is allowed by grade tier alone (Economy below Grade 6, Business from Grade 6, First at Grade 9) and every fare is checked against one global INR 150,000 cap. It ignores the long-haul route rule, travel dates and lead time, fare codes, waivers and discounts, preferred airlines, approval thresholds and whether the policy record exists, so it only ever answers Compliant or Non-compliant. It stands in for a quick keyword/regex or single-prompt LLM check.

### Per-check accuracy

| Check | Labelled cases | Engine | Naive baseline |
|---|---|---|---|
| Grade to policy mapping | 46 | 46/46 (100.0%) | 46/46 (100.0%) |
| Policy lookup | 46 | 46/46 (100.0%) | 45/46 (97.8%) |
| Cabin | 45 | 44/45 (97.8%) | 40/45 (88.9%) |
| Fare code | 45 | 45/45 (100.0%) | 40/45 (88.9%) |
| Fare cap | 45 | 45/45 (100.0%) | 35/45 (77.8%) |
| Travel date | 46 | 46/46 (100.0%) | 43/46 (93.5%) |
| Lead time (advance purchase) | 42 | 40/42 (95.2%) | 32/42 (76.2%) |
| Preferred airline | 45 | 45/45 (100.0%) | 41/45 (91.1%) |
| Approval threshold | 45 | 45/45 (100.0%) | 34/45 (75.6%) |

### Where the engine disagrees with the labels

| Case | Field | Label | Engine | Written rule behind the label |
|---|---|---|---|---|
| P32 `grade7_london_short_notice_no_written_exception` | Final decision | Approval required | Compliant | R7: CP-002 says 'Must book at least 3 days in advance'. No written source gives LHR/JFK an exception, so 1 day needs VP approval. |
| P32 `grade7_london_short_notice_no_written_exception` | Lead time (advance purchase) | approval | waiver | R7: CP-002 says 'Must book at least 3 days in advance'. No written source gives LHR/JFK an exception, so 1 day needs VP approval. |
| P33 `cp002_weather_waiver_short_notice` | Final decision | Compliant | Approval required | R7: CP-004 gives every traveller departing BOM a 2-day lead time while WX-2026-INDIA is active; 2 >= 2. |
| P33 `cp002_weather_waiver_short_notice` | Lead time (advance purchase) | waiver | approval | R7: CP-004 gives every traveller departing BOM a 2-day lead time while WX-2026-INDIA is active; 2 >= 2. |
| P46 `word_first_is_not_a_cabin_request` | Cabin | pass | adjusted | R2: 'my first trip' asks for no cabin, so nothing was adjusted. |

### Method

- Each case runs through `resolve_booking_policy` (prompt text, or `grade N` text built from the case) and `evaluate_policy_checks` with the seed policy dict, the case's eligible waivers and a fixed `today`. No Neo4j, Chroma or network calls.
- Eligible waivers per case are validated against the seed waiver dates, origins and routes before the run.
- `evaluate_policy_checks` expects the fare after any corporate discount, so the harness applies `booking_agent`'s pre-audit step first: the seed CORP-AI-ANNUAL percentage off non-live Air India fares. That step is mirrored, not imported; `tests/test_policy_audit.py` covers the real one.
- Only checks whose outcome the written rules determine are labelled (for example, lead time is not labelled for an invalid date).

## Retrieval quality: dense vs BM25 vs hybrid

Questions: 36 hand-labelled (25 paraphrased, 11 keyword). Vector store: persistent (all-MiniLM-L6-v2).

| Method | Hit@1 | Hit@3 | Hit@6 | MRR | Hit@3 paraphrased | Hit@3 keyword | Missed (not in top 6) |
|---|---|---|---|---|---|---|---|
| Hybrid RRF (production) | 83% | 92% | 97% | 0.88 | 88% | 100% | R16 |
| Dense only (MiniLM) | 83% | 94% | 97% | 0.89 | 96% | 91% | R18 |
| BM25 only | 61% | 81% | 86% | 0.70 | 76% | 91% | R02, R06, R10, R15, R16 |

Hit@k = share of questions with at least one correct source in the top k excerpts. MRR = mean of 1 / rank of the first correct source (0 when missed).

## Surge simulator: demand forecast backtest

Backtest: 22 destinations x 3 cutoffs (2026-11-13, 2026-10-16, 2026-09-18), 28-day horizon, data through 2026-12-11. Target: each city's daily share of English Wikipedia page views (demand proxy).

| Model | MASE (lower is better) | Weighted quantile loss | 80% interval coverage | Windows |
|---|---|---|---|---|
| Seasonal naive (repeat last week) | 0.84 | 0.114 | n/a (no interval) | 66 |
| Chronos-2, history only (production) | 0.63 | 0.058 | 82% | 66 |
| Chronos-2 + holidays | 0.65 | 0.060 | 77% | 66 |
| Chronos-2 + holidays & weather | 0.64 | 0.060 | 77% | 66 |

MASE < 1 means more accurate than the seasonal-naive forecast's typical in-sample error. 80% interval coverage should be near 80% if the q10-q90 band is calibrated.

## Surge simulator: fine-tuned vs pretrained Chronos-2

Full fine-tune of all weights on page-view history up to 2026-08-07 (validation to 2026-09-04; best checkpoint by validation loss kept): 300 steps, learning rate 1e-05, batch 16, context 512 days, 19 min on CPU. Tested on 6 later cutoffs (2026-09-04 to 2026-11-13) x 22 cities, 28-day horizon; no test day was trained on.

| Model | MASE (lower is better) | Weighted quantile loss | 80% interval coverage | Windows |
|---|---|---|---|---|
| Seasonal naive (repeat last week) | 0.889 | 0.1169 | n/a (no interval) | 132 |
| Chronos-2 pretrained (zero-shot) | 0.675 | 0.0617 | 80% | 132 |
| Chronos-2 fine-tuned | 0.681 | 0.0617 | 81% | 132 |

Pretrained model, hardest cities (MASE): SGN 1.24, MEL 0.99, CDG 0.98; easiest: AMS 0.39, DXB 0.39, CMB 0.39.
Saved run (about 20 minutes); re-run with `python -m evals.eval_finetune`.

## RAG and booking latency: before vs after

| Request type | Before p50 | After p50 | Before p95 | After p95 | p50 change |
|---|---|---|---|---|---|
| Policy question, first time asked | 78 ms | 25 ms | 96 ms | 27 ms | 3.1x faster |
| Policy question, asked again | 90 ms | 9 ms | 141 ms | 12 ms | 9.9x faster |
| Booking, weather not cached (network) | 1631 ms | 787 ms | 3976 ms | 867 ms | 2.1x faster |
| Booking, weather cached (< 30 min) | 846 ms | 10 ms | 1588 ms | 11 ms | 86.3x faster |

Where the time went (p50 per request):

| Stage | Before | After |
|---|---|---|
| Query embedding + vector search (4 collections) | 63.1 ms | 22.9 ms |
| Reading collections for BM25 | 7.8 ms | 0.1 ms |
| BM25 scoring | 4.0 ms | 0.8 ms |
| Weather lookup in booking trace | 725.2 ms | 749.5 ms |
| Weather lookup in flight evaluation | 756.5 ms | 0.0 ms |

Both runs: same benchmark script, mock graph (Neo4j unreachable), mock provider, deterministic agent, Python 3.14.10. Before = commit e912d7f (timings only, no fixes). After generated 2026-12-11T19:04:07+00:00.

### After: full stage breakdown

Environment: mock graph (Neo4j unreachable), persistent Chroma, mock provider, deterministic agent, generated 2026-12-11T19:04:07+00:00.

First request after startup: **90 ms**

| Request type | Requests | p50 | p95 |
|---|---|---|---|
| Policy question, first time asked | 12 | 25 ms | 27 ms |
| Policy question, asked again | 24 | 9 ms | 12 ms |
| Booking, weather not cached (network) | 6 | 787 ms | 867 ms |
| Booking, weather cached (< 30 min) | 18 | 10 ms | 11 ms |

Slowest stages, policy question, first time asked (p50 per request; nested stages are included in their parents):

| Stage | p50 | p95 | Calls / request |
|---|---|---|---|
| `retrieval.documents` | 24.5 ms | 25.8 ms | 1.0 |
| `retrieval.documents.vector_search` | 22.9 ms | 24.7 ms | 4.0 |
| `retrieval.documents.bm25` | 0.8 ms | 0.9 ms | 1.0 |
| `retrieval.entities` | 0.6 ms | 0.8 ms | 1.0 |
| `retrieval.documents.corpus_load` | 0.1 ms | 0.1 ms | 4.0 |
| `retrieval.graph.get_active_waivers` | 0.0 ms | 0.0 ms | 0.5 |

Slowest stages, booking, weather not cached (network) (p50 per request; nested stages are included in their parents):

| Stage | p50 | p95 | Calls / request |
|---|---|---|---|
| `booking.trace` | 749.7 ms | 778.0 ms | 1.0 |
| `booking.trace.weather` | 749.5 ms | 777.5 ms | 1.0 |
| `retrieval` | 24.8 ms | 30.9 ms | 1.0 |
| `retrieval.documents` | 24.1 ms | 29.3 ms | 1.0 |
| `retrieval.documents.vector_search` | 22.8 ms | 27.6 ms | 4.0 |
| `retrieval.documents.bm25` | 0.7 ms | 1.0 ms | 1.0 |
