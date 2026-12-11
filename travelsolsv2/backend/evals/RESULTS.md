# Evaluation results

Generated 2026-12-11T19:10:36+00:00 by `python -m evals.run_all` (from `travelsolsv2/backend`). Do not edit by hand.

## Policy decisions

Not generated yet: `evals/eval_policy.py` is missing.

## Retrieval quality: dense vs BM25 vs hybrid

Questions: 36 hand-labelled (25 paraphrased, 11 keyword). Vector store: persistent (all-MiniLM-L6-v2).

| Method | Hit@1 | Hit@3 | Hit@6 | MRR | Hit@3 paraphrased | Hit@3 keyword | Missed (not in top 6) |
|---|---|---|---|---|---|---|---|
| Hybrid RRF (production) | 83% | 92% | 97% | 0.88 | 88% | 100% | R16 |
| Dense only (MiniLM) | 83% | 94% | 97% | 0.89 | 96% | 91% | R18 |
| BM25 only | 61% | 81% | 86% | 0.70 | 76% | 91% | R02, R06, R10, R15, R16 |

Hit@k = share of questions with at least one correct source in the top k excerpts. MRR = mean of 1 / rank of the first correct source (0 when missed).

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
