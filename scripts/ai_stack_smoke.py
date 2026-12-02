"""Starts one AiStack (disposable DBs, backend, web build, ai-service with the fake LLM), checks health, stops it."""
import os
import sys

import httpx

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ai_test_lib import AiStack, fingerprint_shared_all, leftover_test_dbs  # noqa: E402

if __name__ == "__main__":
    before = fingerprint_shared_all()["sha256"]
    stack = AiStack("aismoke")
    try:
        stack.start()
        print("backend health:", httpx.get(stack.api_url + "/health", timeout=5).status_code)
        print("ai-service health:", httpx.get(stack.ai_url + "/health", timeout=5).status_code)
        login = httpx.post(stack.api_url + "/auth/login", json={"identifier": "reader03", "password": os.environ["EPHURIN_E2E_DEMO_PASSWORD"]}, timeout=10)
        print("author login:", login.status_code)
    finally:
        stack.stop()
    print("teardown_ok:", stack.teardown_ok, "| shared unchanged:", fingerprint_shared_all()["sha256"] == before,
          "| test DBs now:", leftover_test_dbs())
