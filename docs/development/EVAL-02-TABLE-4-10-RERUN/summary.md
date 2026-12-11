# EVAL-02 Table 4.10 rerun — PASS

- Tested commit: `2eef9ada19e722e02a8e5c867ec0be24e2e462c6` (harness fix, based on main `1ea504183888b420b2dd8617ca3359a26b834707`).
- Branch: `eval/table-4-10-rerun`; started 2026-12-11T23:55:53.003519+07:00; finished 2026-12-11T23:59:22.257242+07:00 (UTC+07:00).
- Live model: `gemini-embedding-2`; version `gemini-embedding-2-768-v1`; 768 dimensions; explicit L2 normalization for documents and queries; exact pgvector cosine `<=>`.
- Primary: 216 canonical memories, 21 core-gold queries. Vietnamese diagnostic: 10 queries on the same corpus, reported separately. Core-gold is calibration/regression evidence, not an independent held-out test.
- PostgreSQL 16.15 / pgvector 0.8.6 in dedicated Docker container `eval02-table410-20261211`, endpoint `127.0.0.1:55432/novel_platform`.
- Read from production `HybridRanker`: semantic 0.75, entity_overlap 0.03, temporal 0.08, importance 0.10, relationship 0.04; temporal half-life 12 chapters. No weight tuning.
- Same runtime embedding adapter, materialization service, PostgreSQL semantic repository, hybrid signals and ranker as the system. Semantic candidates: top 20 after chapter cutoff/version/freshness filters. Recent uses the existing chapter-recency baseline helper (chapter descending, memory ID descending for ties).

## Core-gold results @10

| Mode | Recall@10 | MRR@10 | nDCG@10 | Hit rate@10 |
|---|---:|---:|---:|---:|
| recent | 0.409 | 0.329 | 0.316 | 0.714 |
| semantic-only | 0.688 | 0.901 | 0.724 | 1.000 |
| hybrid-v1 | 0.732 | 0.906 | 0.735 | 1.000 |

Core-gold query embedding p50: **1778.160 ms** (21 individually timed query calls, including any rate-limit wait). @5 and @20 and unrounded per-query metrics are in `retrieval-metrics.json`.

## Comparison with EVAL-01

Delta = EVAL-02 minus EVAL-01, calculated before rounding.

| Mode | Delta Recall@10 | Delta MRR@10 | Delta nDCG@10 | Delta hit rate@10 |
|---|---:|---:|---:|---:|
| recent | +0.000000 | +0.000000 | +0.000000 | +0.000000 |
| semantic-only | +0.013605 | -0.001587 | +0.014213 | +0.000000 |
| hybrid-v1 | -0.006803 | +0.000000 | +0.004051 | +0.000000 |

Semantic-only exceeds the 0.01 difference threshold: Recall +0.013605 and nDCG +0.014213. Raw rankings confirm changes in retrieved top-10 membership and ordering. Per-query changes accounting for these aggregate differences are preserved below (macro average over 21 queries).

| Query | EVAL-01 Recall@10 | EVAL-02 Recall@10 | Delta nDCG@10 |
|---|---:|---:|---:|
| rq-0002 | 0.750000 | 0.750000 | +0.012457 |
| rq-0005 | 1.000000 | 1.000000 | +0.059341 |
| rq-0006 | 0.571429 | 0.571429 | +0.034564 |
| rq-0010 | 0.571429 | 0.714286 | +0.132094 |
| rq-0011 | 0.800000 | 0.800000 | -0.005685 |
| rq-0012 | 0.571429 | 0.571429 | +0.002012 |
| rq-0014 | 0.571429 | 0.714286 | +0.052056 |
| rq-0016 | 0.333333 | 0.333333 | -0.031846 |
| rq-0028 | 0.833333 | 0.833333 | +0.000675 |
| rq-0036 | 0.666667 | 0.666667 | +0.013850 |
| rq-0037 | 0.428571 | 0.428571 | -0.004722 |
| rq-0038 | 1.000000 | 1.000000 | +0.033687 |

For example, rq-0035 replaces mem-000070/mem-000204/mem-000211 with mem-000122/mem-000149/mem-000208 in semantic top 10. The frozen labels and recency ranking are unchanged. This rerun creates all 216 embeddings with the live provider (zero reused), while EVAL-01 reused 216 canonical vectors. Those older vectors were not available here for direct comparison. The observed difference is localized to semantic rankings; provider drift or differences in the originating old vectors remain hypotheses, not confirmed causes. EVAL-01 metadata itself names gemini-embedding-2, so the delta must not be attributed to a proven 001-to-2 model switch. No code or weight was changed to improve scores.

## Vietnamese diagnostic @10 — separate aggregate

| Mode | Recall@10 | MRR@10 | nDCG@10 | Hit rate@10 |
|---|---:|---:|---:|---:|
| recent | 0.385 | 0.342 | 0.314 | 0.600 |
| semantic-only | 0.670 | 0.800 | 0.642 | 0.900 |
| hybrid-v1 | 0.749 | 0.817 | 0.695 | 1.000 |

Vietnamese query embedding p50: 1805.959 ms. These 10 queries are not pooled with core-gold.

## Verification and scope

- Fresh database before run; 216 embeddings generated and stored, zero reused, stale or missing. Model/version/dimension/normalization verified before scoring at 2026-12-11T23:58:23.727857+07:00.
- Stored vector L2 norms: 0.999999978957 to 1.000000019092.
- Query version and L2 norms verified; future-chapter and wrong-version survivors: 0. All ranked IDs were validated against canonical input and query cutoffs for all three modes. This is chapter/version safety, not a claim that all prohibited gold-label cases are solved.
- Recomputed @5/@10/@20 aggregates from all 31 raw cases; matched saved metrics. Frozen input SHA-256 hashes matched after execution.
- Credential loaded from the authorized local file into the process environment. No credential value logged or committed. Adapter execution-mode default remains named `offline_test`, but this path invokes the real Gemini client; no fake provider was used.
- Only harness source change: import dataclasses and replace vars(ranker.weights) with dataclasses.asdict(ranker.weights). Production code, inputs and weights unchanged.
- Previous blocker from commit 28240d6c was resolved by the explicitly authorized harness correction. No generation or generation-quality scoring was performed.

## Reproduction commands

The dedicated database was created and migrated in the prior attempt; it still contained no embeddings when this run began. Setup commands are:

```powershell
docker run -d --name eval02-table410-20261211 -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=novel_platform -p 127.0.0.1:55432:5432 pgvector/pgvector:pg16
# From ai-service:
$env:DATABASE_URL='postgresql+psycopg://postgres:postgres@127.0.0.1:55432/novel_platform'
$env:PYTHONPATH=(Get-Location).Path
python -m alembic upgrade head
```

Commands executed for this rerun (from repository root):

```powershell
docker start eval02-table410-20261211
$env:EVAL_CREDENTIAL_FILE='C:\Users\Laptop\OneDrive\Documents\testproject\.env.eval.local'
$env:DATABASE_URL='postgresql+psycopg://postgres:postgres@127.0.0.1:55432/novel_platform'
python -u docs/development/EVAL-02-TABLE-4-10-RERUN/run_retrieval.py
```

For another independent run, use a fresh isolated database; the harness intentionally refuses an existing embedding table with rows.
