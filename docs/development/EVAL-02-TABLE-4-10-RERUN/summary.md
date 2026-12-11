# EVAL-02 Table 4.10 rerun — BLOCKED

No retrieval measurement was completed. These artifacts must not replace Table 4.10.

- Intended tested commit: `1ea504183888b420b2dd8617ca3359a26b834707` (latest origin/main at preflight).
- Branch: `eval/table-4-10-rerun`.
- Live Gemini preflight succeeded with `gemini-embedding-2`, 768 dimensions. Key loaded from the user-designated file into the process environment; no credential value was logged.
- Dedicated Docker container: `eval02-table410-20261211`, PostgreSQL endpoint `127.0.0.1:55432/novel_platform`. Existing Alembic migrations through `0017_plan_edit` succeeded.
- P8 readiness check passed; final cleanup gate remained BLOCKED as required.
- No production code, frozen data or ranking weights were changed.

## Commands executed

From repository root unless stated otherwise:

```powershell
git fetch origin main
git rev-parse origin/main
python scripts/check_p8_cleanup_readiness.py
python scripts/check_p8_final_cleanup_gate.py --expect-blocked
docker run -d --name eval02-table410-20261211 -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=novel_platform -p 127.0.0.1:55432:5432 pgvector/pgvector:pg16
# In ai-service:
$env:DATABASE_URL='postgresql+psycopg://postgres:postgres@127.0.0.1:55432/novel_platform'
$env:PYTHONPATH=(Get-Location).Path
python -m alembic upgrade head
# Back at repository root:
$env:EVAL_CREDENTIAL_FILE='C:\Users\Laptop\OneDrive\Documents\testproject\.env.eval.local'
$env:DATABASE_URL='postgresql+psycopg://postgres:postgres@127.0.0.1:55432/novel_platform'
python -u docs/development/EVAL-02-TABLE-4-10-RERUN/run_retrieval.py
```

The live preflight separately called the unchanged `GeminiEmbeddingProvider.embed_query` on `Aethelgard retrieval evaluation preflight`. It returned 768 dimensions, raw L2 norm `1.0000000154798658`; this single probe is not a query latency benchmark.

## Reproducible blocker

The newly written evaluation harness, not production retrieval, failed while constructing metadata, before seeding, materialization or scoring:

```python
from application.hybrid_ranker import HybridRanker
vars(HybridRanker().weights)
# TypeError: vars() argument must have __dict__ attribute
```

`HybridRankingWeights` is a dataclass with `slots=True`. The harness incorrectly assumes `__dict__` exists. Execution stopped without a corrective patch, following the requested stop-on-error rule. Classification: `EVALUATION_HARNESS`. No production defect is established.

## Core-gold @10

| Mode | Recall | MRR | nDCG | Hit rate |
|---|---|---|---|---|
| recent | not_measured | not_measured | not_measured | not_measured |
| semantic-only | not_measured | not_measured | not_measured | not_measured |
| hybrid-v1 | not_measured | not_measured | not_measured | not_measured |

@5/@20, query embedding p50, index model/version/norm verification and Vietnamese diagnostics: `not_measured`. Empty raw output means no scored queries, not zero retrieval quality.

## EVAL-01 comparison

EVAL-01 reports core @10 recent/semantic/hybrid Recall `0.409486/0.674717/0.738964`, MRR `0.328571/0.902381/0.906349`, nDCG `0.316010/0.709746/0.731047`, hit rate `0.714286/1/1` and query embedding p50 `1478.2939499709755 ms`.

No new deltas can be calculated. EVAL-01 runtime-config and materialization logs identify `gemini-embedding-2`, but its canonical materialization reused 216 existing vectors. Their originating model has not been independently verified here. Do not infer that EVAL-01 and the historical P7-01 gemini-embedding-001 run have identical provenance.

Generation was not run or scored. The requested successful measurement remains incomplete.
