# CTX-RD-01 Live Acceptance Summary

## Result: FAIL

- **Tested Commit**: `b460c2aae926aa6a7e3b8d1c7b6efde2c14b4269`
- **Database**: PostgreSQL 16 + pgvector (`ephurin`)
- **Production Default Policy**: `legacy-v1` (UNCHANGED)
- **Balanced Routing Activation**: NOT YET AUTHORIZED
- **P8-05 Destructive Cleanup Gate**: BLOCKED_PENDING_STABILITY

### Baseline & Guard Verification
- `check_p8_cleanup_readiness.py`: **PASS**
- `check_p8_final_cleanup_gate.py --expect-blocked`: **PASS** (`BLOCKED`)
- Production default policy: `legacy-v1` (**PASS**)

### 1. Legacy Smoke (`legacy-v1`)
- Service start & structured context preview: **PASS**
- Generation pipeline execution: **PASS** (`completed`)
- Routing trace: **PASS** (legacy-compatible, routing trace absent)
- Token budget applied: `12000`

### 2. Balanced-v1 Smoke (`balanced-scope-v1`)
- Semantic retrieval status: `ok`
- Ranking version: `hybrid-v1`
- Hybrid signals resolved: `true`
- Chapter cutoff: `35`
- Semantic limit: `8` (retained: 8)
- Recent events limit: `20` (retained: 20)
- World rules retained: `4`
- Recent participant identity: `normalized-event-participants-v1`
- Routing version: `balanced-scope-v1`
- Routing status: `routed`
- Selected tier: `12000`
- Protected overflow: `false`
- Dropped artifacts: `0`
- Entity scope reduction: `25` -> `5` entities (all non-relevant baggage filtered)
- Story Brain estimated size: `5442` tokens
- Context hash: `19d58f51562a817d076a957137607215fff2bdfb310472a3d6d175a43745adb6`
- Generation success: **PASS** (`completed`)
- Latency: `79.17 ms`

### 3. Temporal Safety
- Future participant leakage (> ch35 cutoff): **0** (PASS)
- Superseded event participant leakage: **0** (PASS)
- Cross-tenant participant leakage: **0** (Tenant isolation PASS)

### 4. Fallback & Rollback
- Semantic / hybrid unavailable -> fallback to legacy: **PASS**
- Scoped package exceeds 24k -> fail closed (`CONTEXT_SCOPE_EXCEEDS_MAX_TIER`): **PASS**
- Flag rollback (`CONTEXT_ROUTING_POLICY=legacy-v1`) -> immediate rollback without DB rebuild: **PASS**
