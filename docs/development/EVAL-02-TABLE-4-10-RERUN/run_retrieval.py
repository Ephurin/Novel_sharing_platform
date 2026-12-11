"""Retrieval-only EVAL-02; production adapters and immutable Frozen_v1 inputs."""
import dataclasses
import hashlib
import json
import math
import os
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT / 'ai-service'), str(ROOT / 'scripts')]
from sqlalchemy import text
from dotenv import dotenv_values
from run_eval_01 import seed_canonical_story, TENANT_ID, STORY_ID, stable_uuid
from infrastructure.database import create_database_engine, create_session_factory
from infrastructure.embedding_providers import GeminiEmbeddingProvider
from infrastructure.postgres_semantic_memory_repository import PostgresSemanticMemoryRepository
from application.semantic_memory_service import SemanticMemoryMaterializationService
from application.hybrid_ranker import HybridRanker
from domain.embeddings import l2_normalize
from benchmarks.p7_embedding_benchmark import evaluate_ranked_ids, aggregate_metrics, recent_rank


def save(name, value):
    (OUT / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def now():
    return datetime.now(timezone(timedelta(hours=7))).isoformat()


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rate_retry(fn):
    for attempt in range(21):
        try:
            return fn()
        except Exception as exc:
            chain = []
            current = exc
            while current is not None:
                chain.append(current)
                current = current.__cause__
            limited = any(getattr(e, 'code', None) == 429 or 'RESOURCE_EXHAUSTED' in str(e) or '429' in str(e) for e in chain)
            if not limited or attempt == 20:
                raise
            print('Rate limit: waiting 60 seconds before retry', flush=True)
            time.sleep(60)


def run():
    env = dotenv_values(os.environ['EVAL_CREDENTIAL_FILE'])
    os.environ['GEMINI_API_KEY'] = env.get('GEMINI_API_KEY') or env.get('GOOGLE_API_KEY') or env['GEMINI_API_KEY_SLOT_1']
    provider = GeminiEmbeddingProvider()
    assert (provider.model, provider.version, provider.dimension) == ('gemini-embedding-2', 'gemini-embedding-2-768-v1', 768)
    paths = {n: ROOT / '.data' / 'Frozen_v1' / n for n in ('memory_chunks_canonical.json', 'core_gold_queries.json', 'vietnamese_diagnostic_queries.json')}
    hashes = {n: sha(p) for n,p in paths.items()}
    memories = json.loads(paths['memory_chunks_canonical.json'].read_text(encoding='utf-8'))['memories']
    splits = {s: json.loads(paths[n].read_text(encoding='utf-8'))['queries'] for s,n in [('core_gold','core_gold_queries.json'),('vietnamese_diagnostic','vietnamese_diagnostic_queries.json')]}
    assert len(memories) == 216 and len(splits['core_gold']) == 21 and len(splits['vietnamese_diagnostic']) == 10
    ranker = HybridRanker()
    config = {'experiment_id':'EVAL-02-TABLE-4-10-RERUN','status':'RUNNING','commit_sha':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),'started_at':now(),'embedding_model':provider.model,'embedding_version':provider.version,'embedding_dimension':768,'normalization':'l2','metric':'cosine','operator':'<=>','modes':['recent','semantic-only','hybrid-v1'],'ks':[5,10,20],'weights':dataclasses.asdict(ranker.weights),'temporal_half_life_chapters':12.0,'semantic_candidate_limit':20,'input_sha256':hashes,'credential_source':'environment populated from user-specified .env.eval.local slot-1; value never logged','database_container':'eval02-table410-20261211','database_endpoint':'127.0.0.1:55432/novel_platform','execution_mode':os.getenv('AI_EXECUTION_MODE','offline_test'),'execution_mode_note':'Existing adapter default permits direct live Gemini calls; no fake provider or guard bypass patches used.','generation':'not_run'}
    save('runtime-config.json',config)
    engine = create_database_engine(os.environ['DATABASE_URL'])
    factory = create_session_factory(engine)
    with engine.connect() as conn:
        config['database_version'] = conn.execute(text('select version()')).scalar()
        config['pgvector_version'] = conn.execute(text("select extversion from pg_extension where extname='vector'")).scalar()
        assert conn.execute(text('select count(*) from narrative.memory_embeddings')).scalar() == 0, 'Fresh embedding table required'
    print('Seeding canonical 216 via EVAL-01 seed_canonical_story',flush=True)
    entities = json.loads((ROOT / '.data/Batch_7/entities.json').read_text(encoding='utf-8'))
    config['entity_metadata_sha256'] = sha(ROOT / '.data/Batch_7/entities.json')
    seed_canonical_story(factory,memories,entities)
    repo = PostgresSemanticMemoryRepository(factory,tenant_id=TENANT_ID)
    print('Materializing all embeddings with production service',flush=True)
    config['materialization'] = rate_retry(lambda: SemanticMemoryMaterializationService(repo,provider).materialize_event_memories(STORY_ID))
    rows = repo.list_embeddings_for_version(STORY_ID,provider.version)
    assert len(rows) == 216
    norms = [math.sqrt(sum(v*v for v in r.embedding)) for r in rows]
    assert all(r.embedding_model == provider.model and r.embedding_version == provider.version and r.embedding_dimension == 768 and r.normalization == 'l2' and math.isclose(n,1,abs_tol=1e-6) for r,n in zip(rows,norms))
    config['pre_measurement_index_verification'] = {'verified_at':now(),'row_count':len(rows),'all_model_version_dimension_normalization_match':True,'min_l2_norm':min(norms),'max_l2_norm':max(norms),'coverage':repo.embedding_coverage(STORY_ID,provider.version)}
    save('runtime-config.json',config)
    event_map = {str(stable_uuid('event',m['memory_id'])):m['memory_id'] for m in memories}
    raw=[]
    metrics={'tested_commit':config['commit_sha'],'splits':{}}
    def mid(match):
        assert match.event_id in event_map
        return event_map[match.event_id]
    for split,queries in splits.items():
        per={m:[] for m in config['modes']}
        latencies=[]
        for q in queries:
            start=time.perf_counter()
            vec=rate_retry(lambda:provider.embed_query(q['query']))
            latency=(time.perf_counter()-start)*1000
            latencies.append(latency)
            vec=l2_normalize(vec,expected_dimension=768)
            matches=repo.search_semantic_memories(STORY_ID,query_embedding=vec,embedding_version=provider.version,chapter_number=int(q['chapter_cutoff']),limit=20)
            assert all(m.embedding_version == provider.version and int(m.chapter_number or 0) <= int(q['chapter_cutoff']) for m in matches)
            signals=repo.get_hybrid_ranking_signals(STORY_ID,query_text=q['query'],chapter_number=int(q['chapter_cutoff']))
            hybrid=ranker.rank(matches,signals=signals,chapter_number=int(q['chapter_cutoff']),limit=20)
            ranked={'recent':recent_rank(memories,int(q['chapter_cutoff']))[:20],'semantic-only':[mid(m) for m in matches],'hybrid-v1':[mid(m) for m in hybrid]}
            for mode,ids in ranked.items():
                assert len(ids)==len(set(ids))
                per[mode].append({'query_id':q['query_id'],'metrics':evaluate_ranked_ids(q,ids)})
            raw.append({'split':split,'query_id':q['query_id'],'query':q['query'],'chapter_cutoff':q['chapter_cutoff'],'query_embedding_latency_ms':latency,'query_embedding_l2_norm':math.sqrt(sum(v*v for v in vec)),'query_embedding_version':provider.version,'ranked_ids':ranked,'semantic_top20':[{'memory_id':mid(m),'chapter_number':m.chapter_number,'cosine_distance':m.cosine_distance,'embedding_version':m.embedding_version} for m in matches],'hybrid_top20':[{'memory_id':mid(m),'hybrid_score':m.hybrid_score} for m in hybrid],'signals':{'query_entity_ids':list(signals.query_entity_ids),'related_entity_ids':list(signals.related_entity_ids)}})
            save('retrieval-raw.json',raw)
            print(split,q['query_id'],'complete',flush=True)
        metrics['splits'][split]={'query_count':len(queries),'query_embedding_latency_ms':{'p50':statistics.median(latencies),'samples':latencies,'includes_rate_limit_waits':True},'modes':{mode:aggregate_metrics(values) for mode,values in per.items()},'per_query':per}
        save('retrieval-metrics.json',metrics)
    assert hashes == {n:sha(p) for n,p in paths.items()}, 'Frozen input changed'
    config.update(status='PASS',finished_at=now(),future_survivors=0,wrong_version_survivors=0)
    save('runtime-config.json',config)
    print('PASS',flush=True)


if __name__ == '__main__':
    try:
        run()
    except Exception as exc:
        errors=[]
        current=exc
        while current is not None:
            errors.append({'type':type(current).__name__,'status_code':getattr(current,'code',None)})
            current=current.__cause__
        save('blocker.json',{'status':'BLOCKED','at':now(),'error_chain':errors})
        print('BLOCKED',json.dumps(errors),flush=True)
        raise SystemExit(1)
