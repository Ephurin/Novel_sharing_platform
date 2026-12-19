from unittest.mock import Mock
from dataclasses import replace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.deps import get_narrative_repository, get_semantic_materializer, require_service_token
from api.narrative_routes import internal_router
from infrastructure.in_memory_narrative_repository import InMemoryNarrativeRepository


NOVEL_ID = "00000000-0000-0000-0000-000000000001"
BRAIN_ID = "00000000-0000-0000-0000-000000000002"
UNKNOWN_ID = "00000000-0000-0000-0000-000000000003"


@pytest.mark.parametrize("identifier,status", [(NOVEL_ID, 202), (BRAIN_ID, 404), (UNKNOWN_ID, 404)])
def test_rebuild_requires_existing_novel(identifier, status):
    repository = InMemoryNarrativeRepository()
    brain = repository.get_story_brain(NOVEL_ID)
    repository._brains[NOVEL_ID] = replace(brain, metadata={"story_brain_id": BRAIN_ID})
    materializer = Mock()
    materializer.materialize_event_memories.return_value = {
        "memory_chunk_count": 47, "embedded_count": 47, "reused_embedding_count": 0,
        "fresh_embedding_count": 47, "stale_embedding_count": 0, "missing_embedding_count": 0,
    }
    app = FastAPI()
    app.include_router(internal_router)
    app.dependency_overrides[require_service_token] = lambda: None
    app.dependency_overrides[get_narrative_repository] = lambda: repository
    app.dependency_overrides[get_semantic_materializer] = lambda: materializer
    with TestClient(app) as client:
        response = client.post(f"/internal/v1/story-brains/{identifier}/semantic-memory/rebuild")
    assert response.status_code == status
    if status == 202:
        assert response.json()["data"] == {
            "story_brain_id": NOVEL_ID, "novel_id": NOVEL_ID, "status": "queued",
        }
        materializer.materialize_event_memories.assert_called_once_with(NOVEL_ID)
    else:
        assert response.json()["detail"]["code"] == "STORY_BRAIN_NOT_FOUND"
        materializer.materialize_event_memories.assert_not_called()
        with pytest.raises(KeyError):
            repository.get_story_brain(identifier, read_only=True)
