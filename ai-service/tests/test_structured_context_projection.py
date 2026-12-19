import os
import uuid
from dataclasses import replace
from pathlib import Path

import pytest
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

from infrastructure.in_memory_narrative_repository import InMemoryNarrativeRepository
from infrastructure.postgres_narrative_repository import PostgresNarrativeRepository
from infrastructure.orm_models import Base, SCHEMA, EventRecord, StateTransitionRecord
from tests.test_state_projection import accept, event_group


@pytest.fixture(params=['memory', 'sqlite', 'postgres'])
def context_repo(request):
    engine = None
    if request.param == 'memory':
        repo = InMemoryNarrativeRepository()
    else:
        if request.param == 'postgres':
            url = os.getenv('TEST_DATABASE_URL')
            if not url:
                pytest.skip('TEST_DATABASE_URL is not configured')
            from alembic import command
            from alembic.config import Config
            root = Path(__file__).resolve().parents[1]
            config = Config(str(root / 'alembic.ini'))
            config.set_main_option('script_location', str(root / 'migrations'))
            config.set_main_option('sqlalchemy.url', url)
            command.upgrade(config, 'head')
            engine = create_engine(url)
        else:
            engine = create_engine('sqlite://', execution_options={'schema_translate_map': {SCHEMA: None}})
            @event.listens_for(engine, 'connect')
            def foreign_keys(connection, _):
                connection.execute('PRAGMA foreign_keys=ON')
            Base.metadata.create_all(engine)
        repo = PostgresNarrativeRepository(sessionmaker(bind=engine, expire_on_commit=False),
            tenant_id=str(uuid.uuid4()), actor_id=str(uuid.uuid4()))
    repo.upsert_entity('story', {'name': 'Minh', 'type': 'PER'})
    yield repo
    if engine:
        engine.dispose()


def add_event(repo, value, chapter, supersedes=None):
    proposals = event_group(value, supersedes=supersedes)
    proposals[0].payload['chapter'] = chapter
    accept(repo, proposals)
    return proposals[0].proposal_id


def health(repo, cutoff):
    context = repo.get_structured_context('story', chapter_number=cutoff, enforce_token_budget=False)
    return next((s['state'].get('health') for s in context.current_states if s['name'] == 'Minh'), None)


def test_cutoff_correction_history_and_replay_order(context_repo):
    repo = context_repo
    add_event(repo, 95, 15)
    root = add_event(repo, 90, 16)
    later = add_event(repo, 70, 18)
    correction = add_event(repo, 100, 16, root)
    assert [health(repo, cutoff) for cutoff in (15, 16, 18, 19)] == [95, 100, 70, 70]
    add_event(repo, 85, 16, correction)
    add_event(repo, 10, 20)
    assert [health(repo, cutoff) for cutoff in (15, 16, 18, 19)] == [95, 85, 70, 70]
    context = repo.get_structured_context('story', chapter_number=19, enforce_token_budget=False)
    ids = {e['event_id'] for e in context.recent_events}
    assert root not in ids and correction not in ids and later in ids


@pytest.mark.parametrize('corruption', ['dangling', 'fork', 'parent_transition'])
def test_cutoff_malformed_history_fails_closed(context_repo, corruption):
    repo = context_repo
    root = add_event(repo, 90, 16)
    correction = add_event(repo, 85, 16, root)
    leaf = add_event(repo, 80, 16, correction)
    target = str(uuid.uuid4()) if corruption == 'dangling' else root
    if isinstance(repo, InMemoryNarrativeRepository):
        brain = repo.get_story_brain('story')
        if corruption == 'parent_transition':
            transitions = tuple({**t, 'new_value': 101} if t.get('event_id') == root else t for t in brain.transitions)
            repo._brains['story'] = replace(brain, transitions=transitions)
        else:
            events = tuple(replace(e, metadata={**e.metadata, 'supersedes_id': target}) if e.event_id == leaf else e for e in brain.events)
            repo._brains['story'] = replace(brain, events=events)
    else:
        with repo._session_factory.begin() as session:
            if corruption == 'parent_transition':
                row = session.scalar(select(StateTransitionRecord).where(StateTransitionRecord.event_id == uuid.UUID(root)))
                row.new_value = 101
            else:
                row = session.get(EventRecord, uuid.UUID(leaf))
                row.event_metadata = {**row.event_metadata, 'supersedes_id': target}
    assert health(repo, 19) is None
