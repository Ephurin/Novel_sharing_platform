"""Holds one AiStack with an author-owned novel that has an active Story Brain, for exploring the Author IDE.
Stop by creating the file STOP_AI_STACK next to this script (or after 40 minutes). Prints URLs only, never secrets."""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from ai_test_lib import AiStack, fingerprint_shared_all, fingerprint_diff  # noqa: E402
from ai_robustness import prepare_active_novel  # noqa: E402

if __name__ == "__main__":
    stop = os.path.join(HERE, "STOP_AI_STACK")
    if os.path.exists(stop):
        os.remove(stop)
    before = fingerprint_shared_all()
    stack = AiStack("aiexplore")
    try:
        stack.start()
        info = prepare_active_novel(stack, {3: "Chương 3: Ô Thản Thành\n\nDược Lão nhắc Tiêu Viêm rằng Dị Hỏa chỉ phục tùng ý chí kiên định."})
        chapters = {n: {"chapter_id": c["chapter_id"], "revision_id": c["revision_id"]} for n, c in info["chapters"].items()}
        with open(os.path.join(HERE, "..", ".ai-explore.json"), "w", encoding="utf-8") as handle:
            json.dump({"web": stack.web_url, "api": stack.api_url, "ai": stack.ai_url, "db": stack.config.db_name,
                       "novel_id": info["novel_id"], "chapters": chapters, "brain_version": info["brain_version"]}, handle, indent=2)
        print(f"HOLD web={stack.web_url} novel={info['novel_id']} brain_version={info['brain_version']}", flush=True)
        deadline = time.time() + 2400
        while not os.path.exists(stop) and time.time() < deadline:
            time.sleep(2)
    finally:
        stack.stop()
        print("teardown_ok:", stack.teardown_ok, "shared changes:", fingerprint_diff(before, fingerprint_shared_all()) or "none", flush=True)
