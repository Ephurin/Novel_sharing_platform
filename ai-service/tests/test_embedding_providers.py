from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from google import genai

from domain.embeddings import EmbeddingProviderError
from infrastructure.embedding_providers import GeminiEmbeddingProvider


@pytest.fixture(autouse=True)
def clean_embedding_environment(monkeypatch):
    for name in (
        "GEMINI_API_KEY", "GOOGLE_API_KEY", "AI_EXECUTION_MODE",
        "BUDGET_GUARD_URL", "BUDGET_GUARD_MODE", "BUDGET_GUARD_AUTH_TOKEN",
    ):
        monkeypatch.delenv(name, raising=False)


def test_guarded_live_embeddings_use_gateway_token_without_provider_key(monkeypatch):
    monkeypatch.setenv("AI_EXECUTION_MODE", " LIVE_FREE_TIER ")
    monkeypatch.setenv("BUDGET_GUARD_URL", "http://budget-gateway:8090/")
    monkeypatch.setenv("BUDGET_GUARD_MODE", "proxy")
    monkeypatch.setenv("BUDGET_GUARD_AUTH_TOKEN", "gateway-token")
    vector = (0.5,) * 768
    client = Mock()
    client.models.embed_content.return_value = SimpleNamespace(
        embeddings=[SimpleNamespace(values=vector)]
    )
    constructor = Mock(return_value=client)
    monkeypatch.setattr(genai, "Client", constructor)

    provider = GeminiEmbeddingProvider()

    assert provider.embed_query("Find the protagonist") == vector
    constructor.assert_called_once()
    assert constructor.call_args.kwargs["api_key"] == "gateway-token"
    options = constructor.call_args.kwargs["http_options"]
    assert options.base_url == "http://budget-gateway:8090"
    assert options.headers == {"Authorization": "Bearer gateway-token"}


@pytest.mark.parametrize("mode,guard_url,guard_mode", [
    ("live_free_tier", "", "proxy"),
    ("live_free_tier", "http://budget-gateway:8090", ""),
    ("offline_test", "", ""),
    ("offline_test", "http://budget-gateway:8090", "proxy"),
])
def test_provider_key_still_required_outside_guarded_live(
    monkeypatch, mode, guard_url, guard_mode,
):
    monkeypatch.setenv("AI_EXECUTION_MODE", mode)
    monkeypatch.setenv("BUDGET_GUARD_URL", guard_url)
    monkeypatch.setenv("BUDGET_GUARD_MODE", guard_mode)

    with pytest.raises(EmbeddingProviderError, match="GEMINI_API_KEY or GOOGLE_API_KEY is required"):
        GeminiEmbeddingProvider()


@pytest.mark.parametrize("key_name", ["GEMINI_API_KEY", "GOOGLE_API_KEY"])
def test_direct_provider_accepts_environment_key(monkeypatch, key_name):
    monkeypatch.setenv(key_name, "provider-key")
    assert GeminiEmbeddingProvider()._api_key == "provider-key"


@pytest.mark.parametrize("guard_url,token", [
    ("http://budget-gateway:8090", ""),
    ("https://untrusted.example", "gateway-token"),
])
def test_guarded_live_still_validates_gateway_before_transport(monkeypatch, guard_url, token):
    monkeypatch.setenv("AI_EXECUTION_MODE", "live_free_tier")
    monkeypatch.setenv("BUDGET_GUARD_URL", guard_url)
    monkeypatch.setenv("BUDGET_GUARD_MODE", "proxy")
    monkeypatch.setenv("BUDGET_GUARD_AUTH_TOKEN", token)
    constructor = Mock()
    monkeypatch.setattr(genai, "Client", constructor)

    with pytest.raises(EmbeddingProviderError, match="GUARD_CONFIGURATION_INVALID"):
        GeminiEmbeddingProvider().embed_query("Find the protagonist")
    constructor.assert_not_called()


def test_offline_guarded_embeddings_remain_disabled(monkeypatch):
    monkeypatch.setenv("AI_EXECUTION_MODE", "offline_test")
    monkeypatch.setenv("BUDGET_GUARD_URL", "http://budget-gateway:8090")
    monkeypatch.setenv("BUDGET_GUARD_MODE", "proxy")
    with pytest.raises(EmbeddingProviderError, match="GUARDED_P1_EMBEDDING_DISABLED"):
        GeminiEmbeddingProvider(api_key="provider-key").embed_query("Find the protagonist")
