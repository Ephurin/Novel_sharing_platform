"""AI-P01: when the writing LLM fails, the job fails with a readable code; no placeholder becomes a draft.

Before the fix, with the default LLM_LOCAL_FALLBACK=true, a provider that answered 503, hung past the timeout
or was down produced the sentence 'Đoạn văn tự động bổ sung dựa trên hướng dẫn: ...'; the job reported
completed with validation passed and the author could accept it as an AI draft.
"""

import hashlib
import socket
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from application.ports import RevisionContent
from application.writing_service import WritingService, writing_failure_error
from core.llm_service import LLMService, LLMServiceError
from infrastructure.orm_models import Base, SCHEMA
from infrastructure.postgres_narrative_repository import PostgresNarrativeRepository
from infrastructure.revision_content_provider import InMemoryRevisionContentProvider

PLACEHOLDER = "Đoạn văn tự động bổ sung"
GUARD_VARS = ("BUDGET_GUARD_URL", "BUDGET_GUARD_MODE", "BUDGET_GUARD_AUTH_TOKEN", "AI_EXECUTION_MODE")


class _StubProvider(BaseHTTPRequestHandler):
    """OpenAI-compatible endpoint whose failure mode is set per server."""

    mode = "error"
    release: threading.Event

    def do_POST(self):  # noqa: N802 (http.server API)
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.mode == "hang":
            self.server.release.wait(10)  # type: ignore[attr-defined]
            return
        body = b'{"error":{"message":"upstream overloaded"}}'
        self.send_response(503)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):  # keep test output quiet
        pass


@pytest.fixture
def provider_url():
    """Yields a factory: mode -> base URL of a provider that fails that way ('down' is a closed port)."""
    servers = []

    def make(mode: str) -> str:
        if mode == "down":
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", 0))
                port = probe.getsockname()[1]
            return f"http://127.0.0.1:{port}/v1"
        handler = type(f"Stub_{mode}", (_StubProvider,), {"mode": mode})
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        server.daemon_threads = True
        server.release = threading.Event()  # type: ignore[attr-defined]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_address[1]}/v1"

    yield make
    for server in servers:
        server.release.set()  # type: ignore[attr-defined]
        server.shutdown()
        server.server_close()


@pytest.fixture(autouse=True)
def default_configuration(monkeypatch):
    # The configuration R11a ran with: no budget guard, LLM_LOCAL_FALLBACK left at its default.
    for key in GUARD_VARS + ("LLM_LOCAL_FALLBACK",):
        monkeypatch.delenv(key, raising=False)


def failing_llm(url: str) -> LLMService:
    llm = LLMService(provider="openai", api_key="test-key", base_url=url, model="stub-model")
    llm.timeout_seconds = 0.5  # the 'hang' case must hit the client timeout quickly
    return llm


@pytest.mark.parametrize("mode", ["error", "hang", "down"])
@pytest.mark.parametrize("local_fallback", [None, "true"])
def test_provider_failure_raises_provider_unavailable_instead_of_a_placeholder(provider_url, monkeypatch, mode, local_fallback):
    if local_fallback is not None:
        monkeypatch.setenv("LLM_LOCAL_FALLBACK", local_fallback)
    llm = failing_llm(provider_url(mode))

    with pytest.raises(LLMServiceError) as raised:
        llm.generate_writing_draft(operation="continue", instruction="Viết tiếp cảnh ở cổng thành")

    assert str(raised.value).startswith("PROVIDER_UNAVAILABLE")
    error = writing_failure_error(raised.value)
    assert error["code"] == "AI_PROVIDER_UNAVAILABLE"
    assert "tạm thời không phản hồi" in error["message"]


def test_non_outage_failure_is_reported_as_is_and_never_as_a_draft(monkeypatch):
    # A missing key is a configuration error, not an outage: the job fails with that message.
    monkeypatch.setenv("LLM_LOCAL_FALLBACK", "true")
    llm = LLMService(provider="openai", api_key="", base_url="http://127.0.0.1:9/v1", model="stub-model")

    with pytest.raises(LLMServiceError, match="Writing generation failed: Missing API key"):
        llm.generate_writing_draft(operation="continue", instruction="Viết tiếp")


@pytest.mark.parametrize("message", ["BUDGET_GUARD_DENIED", "PROVIDER_UNAVAILABLE retry_after=60",
                                     "BUDGET_GUARD_DENIED RPM_LIMIT_EXCEEDED retry_after=12"])
def test_guarded_codes_reach_the_job_unwrapped(monkeypatch, message):
    # Before the fix these were wrapped as 'Writing generation failed: ...', so writing_failure_error never
    # recognised them and the author lost the rate-limit / outage wording.
    llm = LLMService(provider="openai", api_key="test-key", model="stub-model")

    def guarded_failure(**_kwargs):
        raise LLMServiceError(message)

    monkeypatch.setattr(llm, "_call_llm", guarded_failure)
    with pytest.raises(LLMServiceError) as raised:
        llm.generate_writing_draft(operation="continue")
    assert str(raised.value) == message
    expected_code = {"PROVIDER_UNAVAILABLE retry_after=60": "AI_PROVIDER_UNAVAILABLE",
                     "BUDGET_GUARD_DENIED RPM_LIMIT_EXCEEDED retry_after=12": "AI_RATE_LIMITED"}.get(message)
    assert writing_failure_error(raised.value).get("code") == expected_code


@pytest.mark.parametrize("mode", ["error", "hang", "down"])
def test_writing_job_fails_with_code_and_produces_no_draft(provider_url, mode):
    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False},
                           poolclass=StaticPool, execution_options={"schema_translate_map": {SCHEMA: None}})
    Base.metadata.create_all(engine)
    try:
        tenant = str(uuid.uuid4())
        repository = PostgresNarrativeRepository(sessionmaker(bind=engine, expire_on_commit=False), tenant_id=tenant, actor_id=tenant)
        repository.writing_authority_snapshot = lambda job: ()
        repository.writing_rule_authority_snapshot = lambda job: ()
        novel, chapter, revision = (str(uuid.uuid4()) for _ in range(3))
        source = "Kael bước qua tàn tro."
        digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
        revisions = InMemoryRevisionContentProvider([RevisionContent(revision_id=revision, novel_id=novel,
            chapter_id=chapter, content=source, content_hash=digest)])
        service = WritingService(repository=repository, llm_service=failing_llm(provider_url(mode)), revision_provider=revisions)

        queued = service.start_generation(tenant_id=tenant, novel_id=novel, chapter_id=chapter, revision_id=revision,
            content_hash=digest, operation="continue", selection={"start": len(source), "end": len(source), "cursor": len(source)},
            instruction="Viết tiếp cảnh ở cổng thành", idempotency_key=str(uuid.uuid4()), process_inline=False)
        job = service.process_generation(queued.job_id)

        assert job.status == "failed"
        assert job.error and job.error["code"] == "AI_PROVIDER_UNAVAILABLE"
        assert job.draft in (None, "")
        assert job.patch is None
        assert PLACEHOLDER not in repr(job)
    finally:
        engine.dispose()
