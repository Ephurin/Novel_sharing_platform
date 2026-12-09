"""
AI test campaign runner (docs/development/AI-TEST-<date>/). One sub-command per batch; every batch:
  1. fingerprints the shared `ephurin` database (all schemas) + MongoDB before and after,
  2. runs each suite N times, every database-writing run on fresh ephurin_test_* databases (guarded),
  3. appends to runs.csv, rebuilds features.csv / issues.csv / README.md, so finished batches stay usable.

Usage (worktree root, Windows):
  EPHURIN_ALLOW_TEST_DB_MUTATIONS=1 EPHURIN_E2E_DEMO_PASSWORD=... python scripts/run_ai_campaign.py batch1 --rounds 3
Exit codes: 0 every run passed, 1 a run failed, 3 REFUSED (nothing was written).
"""

import argparse
import csv
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from typing import Any, Callable, Dict, List, Optional

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from ai_test_lib import (REPO_ROOT, AI_DIR, RefusedError, clean_env, create_pg_db, drop_pg_db, fingerprint_diff,  # noqa: E402
                         fingerprint_shared_all, git_sha, guard_env, leftover_test_dbs)
from e2e_isolated_stack import DEFAULT_ADMIN_PG_URL, with_database  # noqa: E402

# AI_TEST_EVIDENCE_DIR lets a dry run write outside the evidence folder (never mixed into the official results).
EVIDENCE = os.environ.get("AI_TEST_EVIDENCE_DIR") or os.path.join(REPO_ROOT, "docs", "development", "AI-TEST-2026-12-03")
RUNS_CSV = os.path.join(EVIDENCE, "runs.csv")
RUN_FIELDS = ["dot", "lop", "bo_kiem_thu", "lan", "bat_dau", "thoi_gian_s", "tong", "dat", "loi", "bo_qua", "ket_qua",
              "ghi_chu", "bang_chung"]
BACKEND_AI_TESTS = [
    "src/modules/ai/ai-gateway.test.ts", "src/modules/ai/ai-pipe-01b-ide-e2e.test.ts", "src/modules/ai/autonomous-controller.test.ts",
    "src/modules/ai/entity-profile-gateway.test.ts", "src/modules/ai/entity-review-backlog.test.ts",
    "src/modules/ai/manuscript-import-contract.test.ts", "src/modules/ai/p1-closed-loop-gateway.test.ts",
    "src/modules/ai/writing-drafts.test.ts", "src/modules/ai/writing-drafts.postgres.test.ts",
    "src/modules/ai-copilot/llm-provider.test.ts", "src/modules/novels/accept-draft-contract.test.ts",
    "src/modules/novels/p1-production-persistence.postgres.test.ts", "src/modules/story-context/story-brain-bible.postgres.test.ts",
]
# Excluded: they create throwaway databases without the ephurin_test_ prefix, or need a control URL on `postgres`.
PG_DESELECT = ["tests/test_plan_edit_postgres.py::test_plan_migration_up_down_isolated_database",
               "tests/test_revision_provenance_timestamp_migration.py"]
PYTHON = sys.executable


def now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def password() -> str:
    return os.environ.get("EPHURIN_E2E_DEMO_PASSWORD") or "\0"


def scrub(text: str) -> str:
    text = text.replace(password(), "***").replace(os.path.expanduser("~"), "~")
    return re.sub(r"(Bearer\s+)[^\s\"']+", r"\1***", text)


def append_run(row: Dict[str, Any]) -> None:
    os.makedirs(EVIDENCE, exist_ok=True)
    new = not os.path.exists(RUNS_CSV)
    with open(RUNS_CSV, "a", encoding="utf-8-sig" if new else "utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=RUN_FIELDS)
        if new:
            writer.writeheader()
        writer.writerow({k: row.get(k, "") for k in RUN_FIELDS})


def run_logged(cmd: List[str], cwd: str, env: Dict[str, str], log_path: str, timeout: int) -> int:
    guard_env(env, os.path.basename(log_path))
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    try:
        proc = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
        output, code = proc.stdout + "\n" + proc.stderr, proc.returncode
    except subprocess.TimeoutExpired as error:
        output, code = f"{error.stdout or ''}\n{error.stderr or ''}\nTIMEOUT after {timeout}s", 124
    with open(log_path, "w", encoding="utf-8") as handle:
        handle.write(scrub(output if isinstance(output, str) else str(output)))
    return code


def junit_counts(path: str) -> Dict[str, Any]:
    if not os.path.exists(path):
        return {"tong": 0, "dat": 0, "loi": 0, "bo_qua": 0, "failed": []}
    root = ET.parse(path).getroot()
    cases = root.iter("testcase")
    total = failed = skipped = 0
    failures = []
    for case in cases:
        total += 1
        name = f"{case.get('classname')}::{case.get('name')}"
        if case.find("failure") is not None or case.find("error") is not None:
            failed += 1
            failures.append(name)
        elif case.find("skipped") is not None:
            skipped += 1
    return {"tong": total, "dat": total - failed - skipped, "loi": failed, "bo_qua": skipped, "failed": failures}


def tap_counts(log_path: str) -> Dict[str, Any]:
    text = open(log_path, encoding="utf-8").read() if os.path.exists(log_path) else ""
    get = lambda key: int((re.findall(rf"^# {key} (\d+)", text, re.M) or ["0"])[-1])  # noqa: E731
    failed = re.findall(r"^\s*not ok \d+ - (.+)$", text, re.M)
    return {"tong": get("tests"), "dat": get("pass"), "loi": get("fail"), "bo_qua": get("skipped") + get("todo"),
            "failed": [f.strip() for f in failed]}


# ---- batch 1: layer A ---------------------------------------------------------------------------------------------
def suite_pytest_unit(round_no: int, out: str) -> Dict[str, Any]:
    junit = os.path.join(out, f"a1-ai-service-pytest-r{round_no}.xml")
    log = os.path.join(out, f"a1-ai-service-pytest-r{round_no}.log")
    base = tempfile.mkdtemp(prefix="ai-pytest-")
    env = clean_env({"PYTHONIOENCODING": "utf-8", "LLM_PROVIDER": "fake"})
    code = run_logged([PYTHON, "-m", "pytest", "-p", "no:cacheprovider", "-q", f"--basetemp={base}", f"--junitxml={junit}"],
                      AI_DIR, env, log, 3600)
    return {"code": code, **junit_counts(junit), "log": log, "dbs": []}


def suite_pytest_pg(round_no: int, out: str) -> Dict[str, Any]:
    junit = os.path.join(out, f"a2-ai-service-postgres-r{round_no}.xml")
    log = os.path.join(out, f"a2-ai-service-postgres-r{round_no}.log")
    # docs/author-experience/ax01/*/HANDOFF.md: AX01_TEST_DATABASE_URL is the same isolated database as TEST_DATABASE_URL;
    # only the migration test gets its own empty database.
    dbs = [create_pg_db("aipg"), create_pg_db("aiax01mig")]
    url = lambda name: with_database(DEFAULT_ADMIN_PG_URL, name).replace("postgresql://", "postgresql+psycopg://", 1)  # noqa: E731
    env = clean_env({"PYTHONIOENCODING": "utf-8", "TEST_DATABASE_URL": url(dbs[0]), "DATABASE_URL": url(dbs[0]),
                     "AX01_TEST_DATABASE_URL": url(dbs[0]), "AX01_MIGRATION_DATABASE_URL": url(dbs[1]), "REQUIRE_POSTGRES": "1"})
    base = tempfile.mkdtemp(prefix="ai-pytest-pg-")
    cmd = [PYTHON, "-m", "pytest", "-p", "no:cacheprovider", "-q", "-o", "addopts=", "-m", "postgres_integration",
           f"--basetemp={base}", f"--junitxml={junit}"] + [f"--deselect={d}" for d in PG_DESELECT]
    try:
        # Same preparation as CI (.github/workflows/p8-cutover.yml, p2-setup-provenance.yml): backend migrations and
        # ai-service Alembic on the main test database; Alembic on the AX01 profile database. The AX01 migration
        # database stays empty because that test migrates it itself.
        def node_env(name: str) -> Dict[str, str]:
            return clean_env({"DATABASE_URL": with_database(DEFAULT_ADMIN_PG_URL, name), "MONGODB_URI": "mongodb://[::1]:27017/" + name,
                              "EXPECTED_TEST_DB_NAME": name, "EPHURIN_EXPECTED_TEST_DB": name, "EPHURIN_ALLOW_TEST_DB_MUTATIONS": "1",
                              "NODE_ENV": "test", "DOTENV_CONFIG_PATH": os.path.join(REPO_ROOT, "backend", ".env.example")})
        migrate = ["node", os.path.join("node_modules", "tsx", "dist", "cli.mjs"), "src/core/database/migrate.ts"]
        backend_dir = os.path.join(REPO_ROOT, "backend")
        # Profile remediation tests read the platform tables (novels, chapters, revisions) of the AX01 database too.
        prep = [("prep-backend-migrate-main", migrate, backend_dir, node_env(dbs[0])),
                ("prep-alembic-main", [PYTHON, "-m", "alembic", "upgrade", "head"], AI_DIR, clean_env({"DATABASE_URL": url(dbs[0])}))]
        for label, prep_cmd, cwd, prep_env in prep:
            prep_code = run_logged(prep_cmd, cwd, prep_env, os.path.join(out, f"a2-{label}-r{round_no}.log"), 900)
            if prep_code:
                return {"code": prep_code, "tong": 0, "dat": 0, "loi": 0, "bo_qua": 0, "failed": [], "log": log, "dbs": dbs,
                        "error": f"Chuẩn bị DB thất bại ở bước {label} (exit {prep_code})"}
        code = run_logged(cmd, AI_DIR, env, log, 3600)
    finally:
        dropped = all(drop_pg_db(name) for name in dbs)
        from pymongo import MongoClient
        client = MongoClient("mongodb://[::1]:27017", serverSelectionTimeoutMS=5000)
        try:
            for name in dbs:
                if name.startswith("ephurin_test_") and name in client.list_database_names():
                    client.drop_database(name)
        finally:
            client.close()
    return {"code": code, **junit_counts(junit), "log": log, "dbs": dbs, "dropped": dropped}


def suite_backend_ai(round_no: int, out: str) -> Dict[str, Any]:
    log = os.path.join(out, f"a3-backend-ai-tests-r{round_no}.log")
    env = clean_env({"PYTHON": PYTHON, "LIVE_FREE_TIER_ENABLED": "false", "LIVE_UPSTREAM_FORWARDING": "false", "PYTHONIOENCODING": "utf-8"})
    code = run_logged(["node", "scripts/run-isolated-tests.mjs", *BACKEND_AI_TESTS], os.path.join(REPO_ROOT, "backend"), env, log, 3600)
    counts = tap_counts(log)
    cleaned = '"cleanedUp":true' in open(log, encoding="utf-8").read()
    return {"code": code, **counts, "log": log, "dbs": ["ephurin_test_admin_backend_<timestamp>"], "dropped": cleaned}


# ---- batch 2: layer B scripts + robustness ------------------------------------------------------------------------
def scrub_tree(folder: str) -> None:
    for root, _, files in os.walk(folder):
        for name in files:
            if name.endswith((".json", ".md", ".log", ".txt")):
                path = os.path.join(root, name)
                with open(path, encoding="utf-8", errors="replace") as handle:
                    text = handle.read()
                clean = scrub(text)  # scrub() masks EPHURIN_E2E_DEMO_PASSWORD (read from the seed by ai_campaign.ps1)
                if clean != text:
                    with open(path, "w", encoding="utf-8") as handle:
                        handle.write(clean)


def checkpoint_counts(path: str) -> Dict[str, int]:
    try:
        data = json.load(open(path, encoding="utf-8"))
    except Exception:
        return {"tong": 0, "dat": 0, "loi": 0}
    cps = data.get("checkpoints") or data.get("results") or []
    if isinstance(cps, dict):
        cps = list(cps.values())
    total = len(cps)
    passed = sum(1 for c in cps if isinstance(c, dict) and str(c.get("status") or c.get("result") or "").upper() == "PASS")
    return {"tong": total, "dat": passed, "loi": total - passed}


def stack_script(script: str, out_name: str, out_flag: str, verifier: Optional[tuple] = None):
    def run(round_no: int, out: str) -> Dict[str, Any]:
        from ai_test_lib import AiStack
        folder = os.path.join(out, f"{out_name}-r{round_no}")
        os.makedirs(folder, exist_ok=True)
        stack = AiStack(f"ai{out_name.replace('-', '')}", log=lambda m: print("    " + scrub(m), flush=True))
        code, verify_code, err = 1, None, ""
        try:
            stack.start()
            target = os.path.join(folder, f"{out_name}.json") if out_flag == "--output" else folder
            args = [PYTHON, os.path.join("scripts", script), "--backend-url", stack.api_url, "--ai-service-url", stack.ai_url,
                    "--db-url", stack.pg_url, out_flag, target]
            from ai_test_lib import guard_args
            guard_args(args, script)
            code = run_logged(args, REPO_ROOT, stack.child_env(), os.path.join(folder, "run.log"), 1800)
            if verifier and code == 0:
                vflag, vscript = verifier
                verify_code = run_logged([PYTHON, os.path.join("scripts", vscript), vflag, target], REPO_ROOT, clean_env({"PYTHONIOENCODING": "utf-8"}),
                                         os.path.join(folder, "verify.log"), 600)
        except Exception as error:
            err = f"{type(error).__name__}: {error}"
        finally:
            try:
                with open(stack.ai_log_path, encoding="utf-8", errors="replace") as src, \
                        open(os.path.join(folder, "ai-service.log"), "w", encoding="utf-8") as dst:
                    dst.write(scrub(src.read())[-200000:])
            except Exception:
                pass
            stack.stop()
            scrub_tree(folder)
        evidence = os.path.join(folder, f"{out_name}.json") if out_flag == "--output" else next(
            (os.path.join(folder, f) for f in os.listdir(folder) if f.endswith("evidence.json")), "")
        counts = checkpoint_counts(evidence) if evidence else {"tong": 0, "dat": 0, "loi": 0}
        ok_code = 0 if code == 0 and (verify_code in (None, 0)) else (code or verify_code or 1)
        failed = [] if ok_code == 0 else [f"exit {code}" + (f", verifier exit {verify_code}" if verify_code else "")]
        return {"code": ok_code, **counts, "bo_qua": 0, "failed": failed, "log": os.path.join(folder, "run.log"),
                "dbs": [stack.config.db_name], "dropped": stack.teardown_ok, **({"error": err} if err else {}),
                "verifier": None if not verifier else ("PASS" if verify_code == 0 else f"exit {verify_code}")}
    return run


def suite_b01(round_no: int, out: str) -> Dict[str, Any]:
    folder = os.path.join(out, f"b01-closed-loop-r{round_no}")
    os.makedirs(folder, exist_ok=True)
    target = os.path.join(folder, "b01-closed-loop.json")
    code = run_logged([PYTHON, os.path.join("scripts", "run_ai_pipe_01_p1_closed_loop.py"), "--output", target], REPO_ROOT,
                      clean_env({"PYTHONIOENCODING": "utf-8"}), os.path.join(folder, "run.log"), 900)
    scrub_tree(folder)
    return {"code": code, **checkpoint_counts(target), "bo_qua": 0, "failed": [] if code == 0 else [f"exit {code}"],
            "log": os.path.join(folder, "run.log"), "dbs": []}


def suite_ctx(round_no: int, out: str) -> Dict[str, Any]:
    folder = os.path.join(out, f"b08-ctx-rd-01-r{round_no}")
    os.makedirs(folder, exist_ok=True)
    name = create_pg_db("aictx")
    url = with_database(DEFAULT_ADMIN_PG_URL, name).replace("postgresql://", "postgresql+psycopg://", 1)
    try:
        code = run_logged([PYTHON, os.path.join("scripts", "ai_run_ctx_rd_01.py"), folder], REPO_ROOT,
                          clean_env({"DATABASE_URL": url, "TEST_DATABASE_URL": url, "PYTHONIOENCODING": "utf-8"}), os.path.join(folder, "run.log"), 1800)
    finally:
        dropped = drop_pg_db(name)
    scrub_tree(folder)
    text = open(os.path.join(folder, "run.log"), encoding="utf-8").read()
    checks = re.findall(r"\b(PASS|FAIL)\b", text)
    return {"code": code, "tong": len(checks), "dat": checks.count("PASS"), "loi": checks.count("FAIL"), "bo_qua": 0,
            "failed": [] if code == 0 else [f"exit {code}"], "log": os.path.join(folder, "run.log"), "dbs": [name], "dropped": dropped}


def suite_robustness(round_no: int, out: str) -> Dict[str, Any]:
    from ai_test_lib import AiStack, free_port
    from ai_fake_llm_stub import StubLLM
    import ai_robustness
    folder = os.path.join(out, f"r-robustness-r{round_no}")
    os.makedirs(folder, exist_ok=True)
    stub = StubLLM(free_port(18361, 18399), hang_seconds=40)
    stub.start()
    stack = AiStack("airobust", log=lambda m: print("    " + scrub(m), flush=True),
                    backend_env={"AI_LLM_BASE_URL": stub.base_url, "AI_LLM_TIMEOUT_MS": "3000", "AI_LLM_MODEL": "stub-model"})
    cases: List[Dict[str, Any]] = []
    err = ""
    try:
        stack.start()
        cases = ai_robustness.run_all(stack, stub, folder)
    except Exception as error:
        err = f"{type(error).__name__}: {error}"
    finally:
        try:
            with open(stack.ai_log_path, encoding="utf-8", errors="replace") as src, open(os.path.join(folder, "ai-service.log"), "w", encoding="utf-8") as dst:
                dst.write(scrub(src.read())[-200000:])
        except Exception:
            pass
        stack.stop()
        stub.stop()
        scrub_tree(folder)
    failed = [f"{c['id']} {c['title']}" for c in cases if c["result"] != "PASS"]
    return {"code": 0 if cases and not failed and not err else 1, "tong": len(cases), "dat": len(cases) - len(failed), "loi": len(failed),
            "bo_qua": 0, "failed": failed, "log": os.path.join(folder, "robustness.json"), "dbs": [stack.config.db_name],
            "dropped": stack.teardown_ok, "cases": cases, **({"error": err} if err else {})}


BATCH2 = [("B01 run_ai_pipe_01 (closed loop, trong bộ nhớ)", suite_b01),
          ("B02 run_ai_pipe_01a + verify_01 (persistence)", stack_script("run_ai_pipe_01a_production_persistence.py", "b02-01a", "--output",
                                                                        ("--evidence", "verify_ai_pipe_01_p1_closed_loop_evidence.py"))),
          ("B03 run_ai_pipe_01b (main E2E)", stack_script("run_ai_pipe_01b_main_e2e.py", "b03-01b", "--output-dir")),
          ("B04 run_ai_pipe_02a + verify (idea bootstrap)", stack_script("run_ai_pipe_02a_idea_bootstrap.py", "b04-02a", "--output",
                                                                        ("--evidence-file", "verify_ai_pipe_02a_idea_bootstrap_evidence.py"))),
          ("B05 run_ai_pipe_02b + verify (outline planning)", stack_script("run_ai_pipe_02b_outline_planning.py", "b05-02b", "--output",
                                                                          ("--evidence-file", "verify_ai_pipe_02b_outline_planning_evidence.py"))),
          ("B06 run_ai_pipe_03a + verify (autonomous)", stack_script("run_ai_pipe_03a_autonomous_controller.py", "b06-03a", "--output",
                                                                    ("--evidence", "verify_ai_pipe_03a_autonomous_controller_evidence.py"))),
          ("B07 verify_ctx_rd_01_live_acceptance (qua wrapper)", suite_ctx),
          ("R  ca độ bền (R01–R11)", suite_robustness)]


# ---- batch 3: Selenium UI on the AI stack -------------------------------------------------------------------------
def suite_selenium(browser: str):
    def run(round_no: int, out: str) -> Dict[str, Any]:
        folder = os.path.join(out, f"{browser}-r{round_no}")
        os.makedirs(folder, exist_ok=True)
        cmd = [PYTHON, "-m", "pytest", "-c", "tests/selenium/pytest.ini", "--rootdir", "tests/selenium", "tests/selenium/test_ai_studio.py",
               "--browser", browser, "--ai-stack", "--evidence-dir", folder, "--html", os.path.join(folder, "report.html"),
               "--alluredir", os.path.join(folder, "allure-results"), "--clean-alluredir", "-q", "--tb=line", "-p", "no:cacheprovider"]
        if os.environ.get("AI_SELENIUM_K"):  # dry runs only: a subset of the AI UI tests
            cmd += ["-k", os.environ["AI_SELENIUM_K"]]
        code = run_logged(cmd, REPO_ROOT, clean_env({"PYTHONIOENCODING": "utf-8"}), os.path.join(folder, "pytest.log"), 2700)
        scrub_tree(folder)
        evidence_path = os.path.join(folder, "selenium-evidence.json")
        data = json.load(open(evidence_path, encoding="utf-8")) if os.path.exists(evidence_path) else {}
        results = data.get("results", [])
        cases = [{"id": r["tc"], "title": f"{r['title']} ({browser})", "result": "PASS" if r["result"] == "PASS" else "FAIL",
                  "seconds": r.get("seconds", 0), "details": {"actual": r.get("actual", ""), "screenshot": r.get("screenshot")}} for r in results]
        failed = [f"{c['id']} {c['title']}" for c in cases if c["result"] != "PASS"]
        db = data.get("disposable_database", "")
        return {"code": code if results else (code or 1), "tong": len(cases), "dat": len(cases) - len(failed), "loi": len(failed), "bo_qua": 0,
                "failed": failed, "log": os.path.join(folder, "pytest.log"), "dbs": [db] if db else [],
                "dropped": data.get("teardown_ok"), "cases": cases, "case_lop": "C",
                **({"error": "pytest không ghi selenium-evidence.json"} if not results else {})}
    return run


BATCH3 = [("C Selenium AI (Chrome)", suite_selenium("chrome")), ("C Selenium AI (Edge)", suite_selenium("edge"))]


# ---- batch 4: scripts/p1_final_acceptance.py (own docker compose project, --builtin-fake) --------------------------
# Order from docs/development/integration/p1-author/final-fe-acceptance/evidence/REPRODUCE.md; bridge-config with
# --builtin-fake (AI Service in-process fake LLM, as requested). Infrastructure stages stop the run when they fail.
P1_STAGES = [("provision", True), ("bridge-config", True), ("db-up", True), ("up", True), ("runtime-proof", False),
             ("web-build", False), ("web-assets", False), ("web-units", False), ("web-mounted", False), ("ai-unit", False),
             ("ai-postgres", False), ("backend-regression", False), ("provider-before", False), ("browser-review", False),
             ("provider-after", False)]


def suite_p1_final(round_no: int, out: str) -> Dict[str, Any]:
    folder = os.path.join(out, f"p1-final-r{round_no}")
    os.makedirs(folder, exist_ok=True)
    private = tempfile.mkdtemp(prefix=f"ai-test-p1final-r{round_no}-")  # holds private test secrets: never copied
    script = os.path.join("scripts", "p1_final_acceptance.py")
    # The script calls a bare `python`; Windows resolves it next to the parent interpreter (uv's base Python) before PATH,
    # which lacks the test packages. PYTHONPATH points that interpreter at the test venv's site-packages.
    site = os.path.join(sys.prefix, "Lib", "site-packages")
    env = clean_env({"PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1", "PYTHONPATH": site})
    cases: List[Dict[str, Any]] = []
    project, db_name, err = "", "", ""
    try:
        for stage, infra in P1_STAGES:
            args = [PYTHON, script, stage, "--output", private] + (["--builtin-fake"] if stage == "bridge-config" else [])
            t0 = time.time()
            code = run_logged(args, REPO_ROOT, env, os.path.join(folder, f"stage-{stage}.log"), 3000 if stage in ("up", "browser-review") else 1800)
            cases.append({"id": f"P-{stage}", "title": f"p1_final stage {stage}", "result": "PASS" if code == 0 else "FAIL",
                          "seconds": round(time.time() - t0, 1), "details": {"exit_code": code}})
            print(f"    [p1_final] {stage}: exit {code}", flush=True)
            if stage == "provision":
                cfg = json.load(open(os.path.join(private, "private-stack.json"), encoding="utf-8"))
                project, db_name = cfg["project"], cfg["values"]["POSTGRES_DB"]
                if not db_name.startswith("ephurin_test_"):
                    raise RefusedError(f"p1_final would use database '{db_name}', not ephurin_test_*")
            if code and infra:
                err = f"stage hạ tầng {stage} thất bại (exit {code}); các stage sau không chạy"
                break
    except RefusedError:
        raise
    except Exception as error:
        err = f"{type(error).__name__}: {error}"
    finally:
        if project:
            code = run_logged([PYTHON, script, "cleanup-owned", "--output", private], REPO_ROOT, env, os.path.join(folder, "stage-cleanup-owned.log"), 900)
            cases.append({"id": "P-cleanup-owned", "title": "p1_final stage cleanup-owned", "result": "PASS" if code == 0 else "FAIL",
                          "seconds": 0, "details": {"exit_code": code}})
            # cleanup-owned keeps volumes; this campaign requires the disposable databases to be gone: remove only this project's volumes.
            cfg = json.load(open(os.path.join(private, "private-stack.json"), encoding="utf-8"))
            compose = ["docker", "compose", "--env-file", cfg["env_file"], "-f", os.path.join(REPO_ROOT, "Pipeline_test", "tools", "compose.p123-p3.yml"),
                       "-f", cfg["override"], "-p", project, "down", "-v", "--remove-orphans"]
            down = run_logged(compose, REPO_ROOT, env, os.path.join(folder, "down-volumes.log"), 600)
            left = subprocess.run(["docker", "ps", "-a", "--filter", f"label=com.docker.compose.project={project}", "--format", "{{.Names}}"],
                                  capture_output=True, text=True).stdout.split()
            vols = subprocess.run(["docker", "volume", "ls", "--filter", f"label=com.docker.compose.project={project}", "--format", "{{.Name}}"],
                                  capture_output=True, text=True).stdout.split()
            cases.append({"id": "P-down-volumes", "title": "xoá container và volume (DB tạm) của project", "result": "PASS" if down == 0 and not left and not vols else "FAIL",
                          "seconds": 0, "details": {"containers_left": left, "volumes_left": vols}})
        for name in os.listdir(private):  # sanitized logs and summaries only; private-stack.json and .env.* stay outside
            src = os.path.join(private, name)
            if os.path.isfile(src) and name.endswith((".log", ".jsonl")) or name in ("environment.json", "environment-bridge.json", "runtime-topology.json"):
                shutil.copy2(src, os.path.join(folder, "p1-" + name))
            elif os.path.isdir(src) and name.startswith("browser-"):
                for root, _, files in os.walk(src):
                    for f in files:
                        if f.endswith((".json", ".md", ".txt", ".png")) and os.path.getsize(os.path.join(root, f)) < 3_000_000:
                            rel = os.path.relpath(os.path.join(root, f), private)
                            os.makedirs(os.path.join(folder, os.path.dirname(rel)), exist_ok=True)
                            shutil.copy2(os.path.join(root, f), os.path.join(folder, rel))
        scrub_tree(folder)
    failed = [f"{c['id']}" for c in cases if c["result"] != "PASS"]
    return {"code": 0 if cases and not failed and not err else 1, "tong": len(cases), "dat": len(cases) - len(failed), "loi": len(failed),
            "bo_qua": 0, "failed": failed, "log": os.path.join(folder, "stage-provision.log"), "dbs": [f"{db_name} (container riêng, project {project})"] if db_name else [],
            "dropped": any(c["id"] == "P-down-volumes" and c["result"] == "PASS" for c in cases), "cases": cases, "case_lop": "P",
            **({"error": err} if err else {})}


BATCH4 = [("P p1_final_acceptance --builtin-fake", suite_p1_final)]


BATCH1 = [("A1 ai-service pytest (không postgres)", suite_pytest_unit),
          ("A2 ai-service pytest postgres_integration", suite_pytest_pg),
          ("A3 backend AI tests (run-isolated-tests)", suite_backend_ai)]


def run_batch(name: str, suites, rounds: int, label: str) -> int:
    out = os.path.join(EVIDENCE, name)
    os.makedirs(out, exist_ok=True)
    source = git_sha()
    before = fingerprint_shared_all()
    preexisting = set(leftover_test_dbs())
    print(f"[{name}] sha={source['sha']} shared fingerprint before={before['sha256'][:16]} "
          f"({before['postgres_tables']} PG tables in {before['postgres_schemas']}, {before['mongo_collections']} Mongo collections)", flush=True)
    results = []
    failed_any = False
    for round_no in range(1, rounds + 1):
        for suite_name, func in suites:
            started, t0 = now(), time.time()
            print(f"[{name}] round {round_no}/{rounds}: {suite_name} ...", flush=True)
            try:
                result = func(round_no, out)
            except RefusedError as error:
                print(f"REFUSED: {error}", flush=True)
                return 3
            except Exception as error:  # infrastructure problem in this run; recorded, not hidden
                result = {"code": 99, "tong": 0, "dat": 0, "loi": 0, "bo_qua": 0, "failed": [], "log": "",
                          "error": f"{type(error).__name__}: {error}"}
            ok = result["code"] == 0 and result["loi"] == 0 and result["tong"] > 0
            failed_any |= not ok
            note = result.get("error", "") or ("; ".join(result["failed"][:8]))
            if result.get("dbs"):
                note = (note + " | " if note else "") + f"DB tạm: {', '.join(result['dbs'])} (đã xoá: {result.get('dropped')})"
            suite_label = "R" if suite_name.startswith("R ") else ("C-tong" if suite_name.startswith("C ") else
                                                                  ("P-tong" if suite_name.startswith("P ") else label))
            if result.get("verifier"):
                note = (note + " | " if note else "") + f"verifier: {result['verifier']}"
            row = {"dot": name, "lop": suite_label, "bo_kiem_thu": suite_name, "lan": round_no, "bat_dau": started,
                   "thoi_gian_s": round(time.time() - t0), "tong": result["tong"], "dat": result["dat"], "loi": result["loi"],
                   "bo_qua": result["bo_qua"], "ket_qua": "PASS" if ok else "FAIL", "ghi_chu": scrub(note)[:900],
                   "bang_chung": os.path.relpath(result["log"], EVIDENCE).replace("\\", "/") if result.get("log") else ""}
            append_run(row)
            results.append({**row, "failed": result["failed"], "exit_code": result["code"]})
            for item in result.get("cases", []):
                details = json.dumps(item.get("details", {}), ensure_ascii=False, default=str)
                append_run({"dot": name, "lop": result.get("case_lop", "R-ca"), "bo_kiem_thu": f"{item['id']} {item['title']}", "lan": round_no, "bat_dau": started,
                            "thoi_gian_s": item["seconds"], "tong": 1, "dat": int(item["result"] == "PASS"), "loi": int(item["result"] != "PASS"),
                            "bo_qua": 0, "ket_qua": item["result"], "ghi_chu": scrub(details)[:900], "bang_chung": row["bang_chung"]})
            print(f"  -> {row['ket_qua']} {row['dat']}/{row['tong']} (lỗi {row['loi']}, bỏ qua {row['bo_qua']}) {row['thoi_gian_s']}s", flush=True)
    after = fingerprint_shared_all()
    changes = fingerprint_diff(before, after)
    leftovers = [name for name in leftover_test_dbs() if name not in preexisting]
    summary = {"batch": name, "source": source, "rounds": rounds, "finished": now(),
               "shared_fingerprint_before": before["sha256"], "shared_fingerprint_after": after["sha256"],
               "shared_schemas": before["postgres_schemas"], "shared_tables": before["postgres_tables"],
               "shared_mongo_collections": before["mongo_collections"], "shared_changes": changes,
               "leftover_ephurin_test_databases": leftovers, "preexisting_ephurin_test_databases": sorted(preexisting), "excluded": PG_DESELECT + ["tests/test_writing_cursor_postgres.py (CURSOR_POSTGRES_CONTROL_URL không đặt)"],
               "results": results}
    with open(os.path.join(out, "summary.json"), "w", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=2, ensure_ascii=False)
    print(f"[{name}] shared fingerprint after={after['sha256'][:16]} changes={changes or 'none'} leftover test DBs={leftovers or 'none'}", flush=True)
    return 0 if not failed_any and not changes else 1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("batch", choices=["batch1", "batch2", "batch3", "batch4"])
    parser.add_argument("--only", default="", help="comma-separated suite prefixes, e.g. B01,R")
    parser.add_argument("--rounds", type=int, default=3)
    args = parser.parse_args()
    if os.environ.get("EPHURIN_ALLOW_TEST_DB_MUTATIONS") != "1":
        print("REFUSED: missing EPHURIN_ALLOW_TEST_DB_MUTATIONS=1")
        return 3
    if args.batch == "batch1":
        return run_batch("dot1-lop-A", BATCH1, args.rounds, "A")
    if args.batch == "batch2":
        suites = BATCH2
        if args.only:
            wanted = [p.strip() for p in args.only.split(",") if p.strip()]
            suites = [s for s in BATCH2 if any(s[0].startswith(w) for w in wanted)]
        return run_batch("dot2-lop-B", suites, args.rounds, "B")
    if args.batch == "batch3":
        suites = BATCH3 if not args.only else [s for s in BATCH3 if any(w.strip() in s[0] for w in args.only.split(","))]
        return run_batch("dot3-lop-C", suites, args.rounds, "C")
    if args.batch == "batch4":
        return run_batch("dot4-p1-final", BATCH4, args.rounds, "P")
    return 2


if __name__ == "__main__":
    sys.exit(main())
