"""
Shared safety and stack helpers for the repeated AI test campaign (docs/development/AI-TEST-<date>/).

- guard_env / guard_args: refuse to launch anything whose database variables or --db-url arguments point at a
  database whose name does not start with ephurin_test_ (DATABASE_URL, TEST_DATABASE_URL, MONGODB_URI, ...).
- fingerprint_shared_all: read-only fingerprint of the shared `ephurin` PostgreSQL database across ALL schemas
  (public and the ai-service "narrative" schema) plus the shared MongoDB database.
- AiStack: scripts/e2e_isolated_stack.IsolatedStack (own DBs, migrated + seeded, API + web build) extended with the
  ai-service (FastAPI, LLM_PROVIDER=fake by default, NARRATIVE_REPOSITORY=postgres, Alembic on the same disposable
  database). Ports never touch 4000/5173/8000/8080.
"""

import hashlib
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import time
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import urlsplit

import httpx
import psycopg
from bson import json_util
from psycopg import sql
from pymongo import MongoClient

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from e2e_isolated_stack import (  # noqa: E402
    DEFAULT_ADMIN_PG_URL, DEFAULT_MONGO_BASE_URI, IsolatedStack, RefusedError, StackConfig, assert_single_mongo_server,
    new_test_db_name, port_in_use, with_database)

REPO_ROOT = os.path.dirname(HERE)
AI_DIR = os.path.join(REPO_ROOT, "ai-service")
SAFE_PREFIX = "ephurin_test_"
FORBIDDEN_PORTS = {4000, 5173, 8000, 8080}
SHARED_PG_URL = "postgresql://postgres:postgres@localhost:5432/ephurin"
SHARED_MONGO_DB = "ephurin"
# Variables that only name a server (no database) and are needed by the stack itself.
SERVER_ONLY_KEYS = {"BASE_MONGODB_URI"}
DB_KEY = re.compile(r"(DATABASE|_DB_URL|DB_URL$|MONGO|POSTGRES_DB|PG_URL)", re.I)


def db_name_of(key: str, value: str) -> Optional[str]:
    value = (value or "").strip()
    if not value:
        return None
    if "://" not in value:
        return value if key.upper().endswith(("_DB", "POSTGRES_DB")) else None
    path = urlsplit(value).path.lstrip("/")
    return path.split("?")[0] or ""


def guard_env(env: Dict[str, str], label: str) -> List[str]:
    """Raises RefusedError if any database variable selects a database outside ephurin_test_*. Returns checked keys."""
    checked = []
    for key, value in env.items():
        if not DB_KEY.search(key) or key in SERVER_ONLY_KEYS or key == "EPHURIN_ALLOW_TEST_DB_MUTATIONS":
            continue
        name = db_name_of(key, value)
        if name is None:
            continue
        if not name.startswith(SAFE_PREFIX):
            raise RefusedError(f"[{label}] {key} selects database '{name or '(none)'}', not {SAFE_PREFIX}*; nothing was run")
        checked.append(key)
    return checked


def guard_args(args: Iterable[str], label: str) -> None:
    for item in args:
        if "://" in str(item) and urlsplit(str(item)).scheme.startswith(("postgres", "mongodb")):
            name = urlsplit(str(item)).path.lstrip("/")
            if not name.startswith(SAFE_PREFIX):
                raise RefusedError(f"[{label}] argument selects database '{name}', not {SAFE_PREFIX}*; nothing was run")


def clean_env(extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """Process environment without any inherited database selection, plus `extra`."""
    env = {k: v for k, v in os.environ.items() if not (DB_KEY.search(k) and k not in SERVER_ONLY_KEYS)}
    env.update(extra or {})
    return env


def free_port(start: int, end: int) -> int:
    for port in range(start, end):
        if port in FORBIDDEN_PORTS or port_in_use(port):
            continue
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", port))
            except OSError:
                continue
        return port
    raise RefusedError(f"no free port in {start}-{end}")


# ---- shared database fingerprint (read-only) ----------------------------------------------------------------------
def fingerprint_shared_all() -> Dict[str, Any]:
    tables: Dict[str, Any] = {}
    with psycopg.connect(SHARED_PG_URL, connect_timeout=5) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT current_database()")
            assert cur.fetchone()[0] == "ephurin"
            cur.execute("SELECT schemaname, tablename FROM pg_tables WHERE schemaname NOT IN ('pg_catalog','information_schema') "
                        "ORDER BY schemaname, tablename")
            for schema, table in cur.fetchall():
                cur.execute(sql.SQL("SELECT count(*), md5(coalesce(string_agg(t::text, E'\\n' ORDER BY t::text), '')) FROM {}.{} t")
                            .format(sql.Identifier(schema), sql.Identifier(table)))
                rows, digest = cur.fetchone()
                tables[f"{schema}.{table}"] = {"rows": rows, "md5": digest}
    assert_single_mongo_server(DEFAULT_MONGO_BASE_URI)
    client = MongoClient(DEFAULT_MONGO_BASE_URI, serverSelectionTimeoutMS=5000)
    collections: Dict[str, Any] = {}
    try:
        db = client[SHARED_MONGO_DB]
        for name in sorted(db.list_collection_names()):
            digest = hashlib.sha256()
            count = 0
            for document in db[name].find({}, sort=[("_id", 1)]):
                digest.update(json_util.dumps(document, sort_keys=True).encode("utf-8"))
                count += 1
            collections[name] = {"documents": count, "sha256": digest.hexdigest()}
    finally:
        client.close()
    combined = hashlib.sha256(json.dumps({"pg": tables, "mongo": collections}, sort_keys=True).encode("utf-8")).hexdigest()
    schemas = sorted({key.split(".")[0] for key in tables})
    return {"sha256": combined, "postgres_tables": len(tables), "postgres_schemas": schemas,
            "mongo_collections": len(collections), "tables": tables, "collections": collections,
            "taken_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}


def fingerprint_diff(before: Dict[str, Any], after: Dict[str, Any]) -> List[str]:
    changed = []
    for key in ("tables", "collections"):
        for name in sorted(set(before[key]) | set(after[key])):
            if before[key].get(name) != after[key].get(name):
                changed.append(f"{key}:{name}")
    return changed


# ---- disposable PostgreSQL databases for unit/integration suites -------------------------------------------------
def create_pg_db(gate: str, with_vector: bool = True) -> str:
    name = new_test_db_name(gate)
    assert name.startswith(SAFE_PREFIX)
    with psycopg.connect(DEFAULT_ADMIN_PG_URL, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    if with_vector:
        with psycopg.connect(with_database(DEFAULT_ADMIN_PG_URL, name), autocommit=True) as conn:
            conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
    return name


def drop_pg_db(name: str) -> bool:
    assert name.startswith(SAFE_PREFIX), name
    with psycopg.connect(DEFAULT_ADMIN_PG_URL, autocommit=True) as conn:
        conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))
        return conn.execute("SELECT count(*) FROM pg_database WHERE datname = %s", (name,)).fetchone()[0] == 0


def leftover_test_dbs() -> List[str]:
    with psycopg.connect(DEFAULT_ADMIN_PG_URL) as conn:
        return [r[0] for r in conn.execute("SELECT datname FROM pg_database WHERE datname LIKE 'ephurin_test_%' ORDER BY 1").fetchall()]


# ---- stack with ai-service ----------------------------------------------------------------------------------------
class AiStack(IsolatedStack):
    """IsolatedStack + ai-service on its own port, sharing the disposable PostgreSQL database."""

    def __init__(self, gate: str, llm_provider: str = "fake", ai_env: Optional[Dict[str, str]] = None,
                 log=print, backend_env: Optional[Dict[str, str]] = None):
        backend_port = free_port(4361, 4399)
        web_port = free_port(5361, 5399)
        config = StackConfig(gate=gate, db_name=new_test_db_name(gate), backend_port=backend_port, web_port=web_port,
                             admin_pg_url=DEFAULT_ADMIN_PG_URL, mongo_base_uri=DEFAULT_MONGO_BASE_URI)
        super().__init__(config, log=log)
        self.ai_port = free_port(8361, 8399)
        self.llm_provider = llm_provider
        self.ai_env_extra = ai_env or {}
        self.backend_env_extra = backend_env or {}
        self.service_token = secrets.token_hex(24)
        self.ai_proc: Optional[subprocess.Popen] = None
        self.ai_log_path = os.path.join(config.work_dir, "ai-service.log")
        self.ai_restarts = 0

    @property
    def ai_url(self) -> str:
        return f"http://127.0.0.1:{self.ai_port}"

    @property
    def ai_db_url(self) -> str:
        return self.pg_url.replace("postgresql://", "postgresql+psycopg://", 1)

    def stack_env(self) -> Dict[str, str]:
        return {"AI_SERVICE_URL": self.ai_url, "PLATFORM_SERVICE_TOKEN": self.service_token,
                "LIVE_FREE_TIER_ENABLED": "false", "LIVE_UPSTREAM_FORWARDING": "false", "PAYMENT_GATEWAY": "mock",
                **self.backend_env_extra}

    def ai_service_env(self) -> Dict[str, str]:
        env = clean_env({
            "APP_ENV": "test", "LLM_PROVIDER": self.llm_provider, "NARRATIVE_REPOSITORY": "postgres",
            # Backend origin, as docker-compose.yml (http://backend:4000): the ai-service appends /internal/v1/...
            "DATABASE_URL": self.ai_db_url, "PLATFORM_API_BASE_URL": f"http://127.0.0.1:{self.config.backend_port}",
            "PLATFORM_SERVICE_TOKEN": self.service_token,
            "CORS_ORIGINS": f"{self.web_url},http://localhost:{self.config.web_port}", "EMBEDDING_PROVIDER": "none",
            "PYTHONIOENCODING": "utf-8", **self.ai_env_extra})
        if self.llm_provider == "fake":
            env.update({"OPENAI_API_KEY": "", "GEMINI_API_KEY": "", "GOOGLE_API_KEY": ""})
        guard_env(env, "ai-service")
        return env

    def start(self) -> None:
        if self.ai_port in FORBIDDEN_PORTS or port_in_use(self.ai_port):
            raise RefusedError(f"ai-service port {self.ai_port} unavailable")
        # The backend inherits os.environ: drop inherited DB selections, then point it at this stack's ai-service.
        for key in [k for k in os.environ if DB_KEY.search(k) and k not in SERVER_ONLY_KEYS]:
            os.environ.pop(key)
        os.environ.update(self.stack_env())
        # The worktree has no backend/.env: defaults come from .env.example (dotenv never overrides process env),
        # and every stack gets its own random JWT secrets (needed by migrate/seed too, not only by the API).
        os.environ["DOTENV_CONFIG_PATH"] = os.path.join(REPO_ROOT, "backend", ".env.example")
        os.environ["JWT_ACCESS_SECRET"] = secrets.token_hex(32)
        os.environ["JWT_REFRESH_SECRET"] = secrets.token_hex(32)
        guard_env({**os.environ, **self.db_env()}, "backend")
        super().start()
        self.migrate_ai()
        self.start_ai()

    def migrate_ai(self) -> None:
        env = self.ai_service_env()
        started = time.time()
        result = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=AI_DIR, env=env,
                                capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.steps.append({"name": "ai_service_alembic_upgrade", "exit_code": result.returncode,
                           "duration_seconds": round(time.time() - started, 1)})
        if result.returncode:
            raise RuntimeError("ai-service alembic failed: " + (result.stderr or result.stdout)[-1500:])

    def start_ai(self) -> None:
        env = self.ai_service_env()
        handle = open(self.ai_log_path, "a", encoding="utf-8")
        self._log_handles.append(handle)
        self.ai_proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(self.ai_port)],
                                        cwd=AI_DIR, env=env, stdout=handle, stderr=subprocess.STDOUT)
        self.processes.append(self.ai_proc)
        deadline = time.time() + 60
        while time.time() < deadline:
            try:
                if httpx.get(f"{self.ai_url}/health", timeout=2).status_code < 500:
                    self.log(f"[Stack] ai-service ready: {self.ai_url} (LLM_PROVIDER={self.llm_provider})")
                    return
            except Exception:
                pass
            if self.ai_proc.poll() is not None:
                break
            time.sleep(0.5)
        raise RuntimeError("ai-service did not become healthy; see " + self.ai_log_path)

    def stop_ai(self) -> None:
        if self.ai_proc and self.ai_proc.poll() is None:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.ai_proc.pid)], capture_output=True)
            self.ai_proc.wait(timeout=15)

    def restart_ai(self) -> None:
        self.stop_ai()
        self.ai_restarts += 1
        self.start_ai()

    def child_env(self, extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
        """Environment for a test script run against this stack (all DB selections = this stack's DB)."""
        env = clean_env({**self.db_env(), **self.stack_env(), "TEST_DATABASE_URL": self.pg_url,
                         "PLATFORM_API_BASE_URL": self.api_url, "BACKEND_URL": self.api_url, "PYTHONIOENCODING": "utf-8",
                         **(extra or {})})
        guard_env(env, "test-script")
        return env

    def summary(self) -> Dict[str, Any]:
        return {"database": self.config.db_name, "backend": self.api_url, "web": self.web_url, "ai_service": self.ai_url,
                "llm_provider": self.llm_provider, "ai_restarts": self.ai_restarts, "teardown_ok": self.teardown_ok,
                "ownership": self.ownership}


def git_sha(repo: str = REPO_ROOT) -> Dict[str, Any]:
    exe = os.environ.get("GIT_EXECUTABLE") or "git"
    run = lambda *a: subprocess.run([exe, *a], cwd=repo, capture_output=True, text=True).stdout.strip()  # noqa: E731
    return {"sha": run("rev-parse", "HEAD"), "tracked_dirty": bool(run("status", "--porcelain", "--untracked-files=no"))}
