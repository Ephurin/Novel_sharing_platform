"""
Robustness and author-control cases for the AI features, run against one AiStack (disposable databases) per round.

Fixture (in the disposable database only, like scripts/run_ai_pipe_01a_production_persistence.py): a novel owned by the
seeded author reader03 with Vietnamese chapters and immutable revisions, bootstrapped into an active Story Brain
through the Node API (review queue accepted by the author, baseline activated).

Cases (each returns PASS/FAIL with details):
  R01 HITL bootstrap: proposals pending review are not in approved memory until the author accepts them.
  R02 HITL draft: a completed AI draft that is not accepted leaves chapter, revision head and memory unchanged.
  R03 Idempotent writing generation: same idempotency key -> same job, no second job.
  R04 Idempotent manuscript bootstrap: same idempotency key -> same job.
  R05 Concurrent writing generations on the same chapter: both answered (202/409), chapter unchanged.
  R06 Authorization: reader -> 403 on AI routes; author who does not own the novel -> 403.
  R07 TC-AI-05 consistency check: contradiction found as a warning, nothing modified.
  R08 Vietnamese long chapter (~30k characters) re-analysis completes; names keep their diacritics.
  R09 AI service restart mid-way: requests fail fast while down (503), work again after restart; job resume answered.
  R10 TC-AI-04/06 Copilot with stub provider: ok -> suggestion; 503, hang, off -> 503 AI_001 within 5 s; chapter saved after.
  R11 ai-service provider failure (503 / hang / off) during writing generation -> job fails cleanly, chapter unchanged.
"""

import hashlib
import json
import os
import threading
import time
import unicodedata
import uuid
from typing import Any, Callable, Dict, List, Optional, Tuple

import httpx
import psycopg

PASSWORD_ENV = "EPHURIN_E2E_DEMO_PASSWORD"
VI_CH1 = ("Chương 1: Khởi nguồn Dị Hỏa\n\nTiêu Viêm ngồi xếp bằng trên tảng đá lớn giữa sa mạc Tháp Qua Nhĩ.\n"
          "Quy tắc: Dị Hỏa bài trừ hàn khí tuyệt đối trong phạm vi mười trượng.\n"
          "Hắn chậm rãi vận chuyển đấu khí, Thanh Liên Địa Tâm Hỏa bắt đầu khởi động. Tiêu Viêm vẫn còn sống sau trận chiến.")
VI_CH2 = ("Chương 2: Hàn Băng và Dị Hỏa\n\nHải Ba Đông đứng trên cồn cát nhìn Tiêu Viêm.\n"
          "Không khí lạnh lẽo bao trùm xung quanh, nhưng Dị Hỏa của Tiêu Viêm vẫn rực cháy kiên cường.")


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class Api:
    def __init__(self, base: str):
        self.base = base
        self.client = httpx.Client(timeout=20.0)

    def login(self, identifier: str) -> Dict[str, Any]:
        res = self.client.post(f"{self.base}/auth/login", json={"identifier": identifier, "password": os.environ[PASSWORD_ENV]})
        if res.status_code != 200:
            raise RuntimeError(f"login {identifier} failed: {res.status_code}")
        data = res.json()["data"]
        return {"id": data["user"]["userId"], "headers": {"Authorization": f"Bearer {data['accessToken']}"}}

    def call(self, method: str, path: str, who: Dict[str, Any], **kw) -> httpx.Response:
        return self.client.request(method, f"{self.base}{path}", headers={**who["headers"], **kw.pop("headers", {})}, **kw)


class Fixture:
    def __init__(self, stack, api: Api):
        self.stack, self.api = stack, api
        self.author = api.login("reader03")
        self.novel_id = str(uuid.uuid4())
        self.chapters: Dict[int, Dict[str, str]] = {}
        self.boot_job = ""
        self.brain_version = 1

    def sql(self, query: str, params: tuple = ()) -> List[tuple]:
        with psycopg.connect(self.stack.pg_url, autocommit=True) as conn:
            cur = conn.execute(query, params)
            return cur.fetchall() if cur.description else []

    def add_chapter(self, number: int, content: str, novel_id: Optional[str] = None) -> Dict[str, str]:
        novel_id = novel_id or self.novel_id
        chapter_id, revision_id = str(uuid.uuid4()), str(uuid.uuid4())
        self.sql("INSERT INTO chapters (chapter_id, novel_id, title, chapter_number, content, word_count, status) "
                 "VALUES (%s, %s, %s, %s, %s, %s, 'DRAFT')", (chapter_id, novel_id, f"Chương {number}", number, content, len(content.split())))
        self.sql("INSERT INTO chapter_revisions (revision_id, novel_id, chapter_id, content_hash, content, word_count, source_type, created_by) "
                 "VALUES (%s, %s, %s, %s, %s, %s, 'AUTHOR_MANUAL', %s)",
                 (revision_id, novel_id, chapter_id, sha(content), content, len(content.split()), self.author["id"]))
        self.sql("UPDATE chapters SET latest_revision_id = %s WHERE chapter_id = %s", (revision_id, chapter_id))
        record = {"chapter_id": chapter_id, "revision_id": revision_id, "content_hash": sha(content), "content": content}
        if novel_id == self.novel_id:
            self.chapters[number] = record
        return record

    def create_novel(self, novel_id: Optional[str] = None) -> str:
        novel_id = novel_id or self.novel_id
        self.sql("INSERT INTO novels (novel_id, author_id, title, slug, synopsis, status) VALUES (%s, %s, %s, %s, %s, 'DRAFT')",
                 (novel_id, self.author["id"], f"Độ bền AI {novel_id[:8]}", f"ai-robust-{novel_id[:8]}", "Truyện tạm cho kiểm thử độ bền AI."))
        return novel_id

    def chapter_state(self, number: int) -> Tuple[str, str]:
        row = self.sql("SELECT content, latest_revision_id FROM chapters WHERE chapter_id = %s", (self.chapters[number]["chapter_id"],))[0]
        return sha(row[0] or ""), str(row[1])

    def memory(self) -> Tuple[int, Any]:
        res = self.api.call("GET", f"/ai/story-brains/{self.novel_id}/memory", self.author)
        body = res.json().get("data") if res.headers.get("content-type", "").startswith("application/json") else None
        return res.status_code, body

    def wait_job(self, job_id: str, terminal=("completed", "failed", "waiting_review", "cancelled"), seconds: int = 90) -> Dict[str, Any]:
        data: Dict[str, Any] = {}
        deadline = time.time() + seconds
        while time.time() < deadline:
            res = self.api.call("GET", f"/ai/jobs/{job_id}", self.author)
            if res.status_code == 200:
                data = res.json()["data"]
                if data.get("status") in terminal:
                    return data
            time.sleep(1.0)
        return {**data, "status": data.get("status", "timeout"), "_timed_out": True}

    def generation(self, number: int, key: Optional[str] = None, instruction: str = "Viết tiếp đoạn sau.") -> httpx.Response:
        ch = self.chapters[number]
        return self.api.call("POST", "/ai/writing/generations", self.author, json={
            "novel_id": self.novel_id, "chapter_id": ch["chapter_id"], "revision_id": ch["revision_id"], "content_hash": ch["content_hash"],
            "operation": "continue", "instruction": instruction, "expected_brain_version": self.brain_version,
            "selection": {"start": len(ch["content"]), "end": len(ch["content"]), "cursor": len(ch["content"])},
            "idempotency_key": key or str(uuid.uuid4())})


def prepare_active_novel(stack, extra_chapters: Optional[Dict[int, str]] = None) -> Dict[str, Any]:
    """Author-owned novel (disposable DB) with chapters 1-2 (+extra), bootstrapped from chapter 1 into an active Story Brain
    by the author: review queue accepted, baseline activated. Used by the Selenium AI tests."""
    api = Api(stack.api_url)
    fx = Fixture(stack, api)
    fx.create_novel()
    fx.add_chapter(1, VI_CH1)
    fx.add_chapter(2, VI_CH2)
    for number, content in (extra_chapters or {}).items():
        fx.add_chapter(number, content)
    res = api.call("POST", "/ai/story-brains/bootstrap/from-manuscript", fx.author, json={
        "novel_id": fx.novel_id, "idempotency_key": f"selenium-boot-{fx.novel_id}",
        "revisions": [{"chapter_id": fx.chapters[1]["chapter_id"], "revision_id": fx.chapters[1]["revision_id"],
                       "content_hash": fx.chapters[1]["content_hash"], "chapter_number": 1}],
        "locale": "vi-VN", "options": {"extract_world_rules": True, "build_embeddings": False, "require_review_for_all": True}})
    assert res.status_code == 202, f"bootstrap {res.status_code} {res.text[:200]}"
    job = res.json()["data"]["job_id"]
    fx.wait_job(job, ("waiting_review", "completed", "failed"))
    queue = api.call("GET", f"/ai/story-brains/{fx.novel_id}/review-queue", fx.author).json().get("data", [])
    groups: Dict[str, List[str]] = {}
    for item in queue:
        groups.setdefault(item["dependency_group_id"], []).append(item["proposal_id"])
    version = 1
    for gid, ids in groups.items():
        acc = api.call("POST", f"/ai/proposal-groups/{gid}/accept", fx.author, json={"proposal_ids": ids, "expected_brain_version": version})
        assert acc.status_code == 200, f"accept {acc.status_code} {acc.text[:200]}"
        version = acc.json()["data"]["brain_version"]
    act = api.call("POST", f"/ai/story-brains/{fx.novel_id}/baseline/activate", fx.author, json={"job_id": job})
    assert act.status_code == 200, f"activate {act.status_code} {act.text[:200]}"
    fx.brain_version = int(fx.sql("SELECT brain_version FROM narrative.story_brains WHERE novel_id = %s", (fx.novel_id,))[0][0])
    return {"novel_id": fx.novel_id, "chapters": fx.chapters, "brain_version": fx.brain_version, "fixture": fx}


def case(cases: List[Dict[str, Any]], cid: str, title: str, func: Callable[[], Dict[str, Any]]) -> None:
    started = time.time()
    try:
        details = func()
        ok = bool(details.pop("_ok"))
    except Exception as error:  # recorded as FAIL with the reason
        details, ok = {"error": f"{type(error).__name__}: {error}"}, False
    cases.append({"id": cid, "title": title, "result": "PASS" if ok else "FAIL", "seconds": round(time.time() - started, 1), "details": details})
    print(f"  [{cid}] {'PASS' if ok else 'FAIL'} {title}", flush=True)


def run_all(stack, stub, out_dir: str) -> List[Dict[str, Any]]:
    api = Api(stack.api_url)
    fx = Fixture(stack, api)
    cases: List[Dict[str, Any]] = []
    fx.create_novel()
    fx.add_chapter(1, VI_CH1)
    fx.add_chapter(2, VI_CH2)

    def r01() -> Dict[str, Any]:
        res = api.call("POST", "/ai/story-brains/bootstrap/from-manuscript", fx.author, json={
            "novel_id": fx.novel_id, "idempotency_key": f"robust-boot-{fx.novel_id}",
            "revisions": [{"chapter_id": fx.chapters[1]["chapter_id"], "revision_id": fx.chapters[1]["revision_id"],
                           "content_hash": fx.chapters[1]["content_hash"], "chapter_number": 1}],
            "locale": "vi-VN", "options": {"extract_world_rules": True, "build_embeddings": False, "require_review_for_all": True}})
        assert res.status_code == 202, f"bootstrap {res.status_code} {res.text[:200]}"
        fx.boot_job = res.json()["data"]["job_id"]
        job = fx.wait_job(fx.boot_job, ("waiting_review", "completed", "failed"))
        queue = api.call("GET", f"/ai/story-brains/{fx.novel_id}/review-queue", fx.author).json().get("data", [])
        mem_status, mem_before = fx.memory()
        pending_ids = [str(q.get("proposal_id")) for q in queue if q.get("proposal_id")]
        before_text = json.dumps(mem_before or {}, ensure_ascii=False)
        counts_before = {k: len(v) for k, v in (mem_before or {}).items() if isinstance(v, list)}
        leaked = [pid for pid in pending_ids if pid in before_text]
        groups: Dict[str, List[str]] = {}
        for item in queue:
            groups.setdefault(item["dependency_group_id"], []).append(item["proposal_id"])
        version = 1
        for gid, ids in groups.items():
            acc = api.call("POST", f"/ai/proposal-groups/{gid}/accept", fx.author, json={"proposal_ids": ids, "expected_brain_version": version})
            assert acc.status_code == 200, f"accept {acc.status_code} {acc.text[:200]}"
            version = acc.json()["data"]["brain_version"]
        act = api.call("POST", f"/ai/story-brains/{fx.novel_id}/baseline/activate", fx.author, json={"job_id": fx.boot_job})
        assert act.status_code == 200, f"activate {act.status_code} {act.text[:200]}"
        fx.brain_version = int(fx.sql("SELECT brain_version FROM narrative.story_brains WHERE novel_id = %s", (fx.novel_id,))[0][0])
        _, mem_after = fx.memory()
        counts_after = {k: len(v) for k, v in (mem_after or {}).items() if isinstance(v, list)}
        approved_before = sum(counts_before.get(k, 0) for k in ("entities", "facts", "events"))
        approved_after = sum(counts_after.get(k, 0) for k in ("entities", "facts", "events"))
        return {"_ok": job.get("status") in ("waiting_review", "completed") and bool(queue) and not leaked
                and approved_before == 0 and approved_after > 0,
                "job_status": job.get("status"), "pending_proposals": len(queue), "memory_status_before_accept": mem_status,
                "memory_counts_before_accept": counts_before, "memory_counts_after_accept": counts_after,
                "pending_proposal_ids_in_memory_before_accept": leaked, "brain_version": fx.brain_version}
    case(cases, "R01", "Tác giả quyết định: đề xuất chưa duyệt không vào bộ nhớ chính thức", r01)

    def r02() -> Dict[str, Any]:
        before_ch, before_mem = fx.chapter_state(2), fx.memory()[1]
        res = fx.generation(2)
        assert res.status_code == 202, f"generation {res.status_code} {res.text[:200]}"
        job = fx.wait_job(res.json()["data"]["job_id"], ("completed", "failed"))
        after_ch, after_mem = fx.chapter_state(2), fx.memory()[1]
        return {"_ok": job.get("status") == "completed" and before_ch == after_ch and before_mem == after_mem,
                "job_status": job.get("status"), "validation": job.get("validation_status"), "has_patch": bool(job.get("patch")),
                "chapter_unchanged": before_ch == after_ch, "memory_unchanged": before_mem == after_mem}
    case(cases, "R02", "Tác giả quyết định: bản nháp AI chưa chấp nhận không đổi chương và bộ nhớ", r02)

    def r03() -> Dict[str, Any]:
        key = f"robust-idem-{uuid.uuid4().hex[:12]}"
        first, second = fx.generation(2, key), fx.generation(2, key)
        ids = [r.json().get("data", {}).get("job_id") for r in (first, second) if r.status_code in (200, 202)]
        count = fx.sql("SELECT count(*) FROM narrative.writing_generations WHERE idempotency_key LIKE %s", (f"%{key}%",))[0][0] \
            if fx.sql("SELECT 1 FROM information_schema.columns WHERE table_schema='narrative' AND table_name='writing_generations' AND column_name='idempotency_key'") else None
        return {"_ok": len(ids) == 2 and ids[0] == ids[1], "statuses": [first.status_code, second.status_code], "job_ids": ids, "rows_with_key": count}
    case(cases, "R03", "Gửi lại cùng yêu cầu viết (idempotent) trả cùng job", r03)

    def r04() -> Dict[str, Any]:
        payload = {"novel_id": fx.novel_id, "idempotency_key": f"robust-boot-{fx.novel_id}",
                   "revisions": [{"chapter_id": fx.chapters[1]["chapter_id"], "revision_id": fx.chapters[1]["revision_id"],
                                  "content_hash": fx.chapters[1]["content_hash"], "chapter_number": 1}],
                   "locale": "vi-VN", "options": {"extract_world_rules": True, "build_embeddings": False, "require_review_for_all": True}}
        res = api.call("POST", "/ai/story-brains/bootstrap/from-manuscript", fx.author, json=payload)
        job = res.json().get("data", {}).get("job_id") if res.status_code in (200, 202) else None
        return {"_ok": (job == fx.boot_job) or res.status_code == 409, "status": res.status_code, "same_job": job == fx.boot_job,
                "body": res.text[:200] if job != fx.boot_job else ""}
    case(cases, "R04", "Gửi lại bootstrap cùng khoá: không tạo job mới", r04)

    def r05() -> Dict[str, Any]:
        before = fx.chapter_state(2)
        results: List[Optional[httpx.Response]] = [None, None]

        def go(i: int) -> None:
            results[i] = Api(stack.api_url).call("POST", "/ai/writing/generations", fx.author, json={
                "novel_id": fx.novel_id, "chapter_id": fx.chapters[2]["chapter_id"], "revision_id": fx.chapters[2]["revision_id"],
                "content_hash": fx.chapters[2]["content_hash"], "operation": "continue", "instruction": f"Song song {i}",
                "expected_brain_version": fx.brain_version, "idempotency_key": str(uuid.uuid4()),
                "selection": {"start": len(VI_CH2), "end": len(VI_CH2), "cursor": len(VI_CH2)}})
        threads = [threading.Thread(target=go, args=(i,)) for i in range(2)]
        [t.start() for t in threads]
        [t.join(60) for t in threads]
        codes = [r.status_code if r is not None else None for r in results]
        jobs = [r.json()["data"]["job_id"] for r in results if r is not None and r.status_code == 202]
        finals = [fx.wait_job(j, ("completed", "failed")).get("status") for j in jobs]
        return {"_ok": all(c in (202, 409) for c in codes) and all(s in ("completed", "failed") for s in finals) and fx.chapter_state(2) == before,
                "statuses": codes, "job_final_status": finals, "chapter_unchanged": fx.chapter_state(2) == before}
    case(cases, "R05", "Hai yêu cầu viết đồng thời trên cùng truyện", r05)

    def r06() -> Dict[str, Any]:
        reader = api.login("reader04")
        fx.sql("UPDATE users SET role = 'AUTHOR' WHERE email = 'reader05@example.com'")  # disposable DB only
        other_author = api.login("reader05")
        checks = {
            "reader_generation": fx.api.call("POST", "/ai/writing/generations", reader, json={"novel_id": fx.novel_id}).status_code,
            "reader_memory": fx.api.call("GET", f"/ai/story-brains/{fx.novel_id}/memory", reader).status_code,
            "reader_copilot": fx.api.call("POST", "/ai/copilot/suggestions", reader, json={"novelId": fx.novel_id, "instruction": "Gợi ý"}).status_code,
            "other_author_memory": fx.api.call("GET", f"/ai/story-brains/{fx.novel_id}/memory", other_author).status_code,
            "other_author_brainstorm": fx.api.call("POST", f"/ai/story-brains/{fx.novel_id}/brainstorm", other_author, json={"target": "all"}).status_code,
            "other_author_generation": fx.api.call("POST", "/ai/writing/generations", other_author, json={
                "novel_id": fx.novel_id, "chapter_id": fx.chapters[2]["chapter_id"], "revision_id": fx.chapters[2]["revision_id"],
                "content_hash": fx.chapters[2]["content_hash"], "operation": "continue", "expected_brain_version": fx.brain_version}).status_code,
        }
        return {"_ok": all(code == 403 for code in checks.values()), **checks}
    case(cases, "R06", "Phân quyền: độc giả và tác giả không sở hữu truyện bị 403", r06)

    def r07() -> Dict[str, Any]:
        mem = fx.memory()[1] or {}
        names = [e.get("name") for e in mem.get("entities", []) if e.get("name")]
        name = next((n for n in names if "Tiêu Viêm" in n), names[0] if names else "Tiêu Viêm")
        content = f"Chương 3\n\nTrong trận chiến cuối, {name} đã hy sinh để bảo vệ sa mạc."
        ch = fx.add_chapter(3, content)
        before_mem, before_ch = mem, fx.chapter_state(3)
        res = api.call("POST", f"/ai/story-brains/{fx.novel_id}/author-operation", fx.author, json={
            "operation": "check_consistency", "chapter_id": ch["chapter_id"], "revision_id": ch["revision_id"],
            "content_hash": ch["content_hash"], "content": content})
        data = res.json().get("data") if res.status_code == 200 else res.text[:300]
        findings = (data or {}).get("findings", data if isinstance(data, list) else []) if isinstance(data, (dict, list)) else []
        return {"_ok": res.status_code == 200 and isinstance(findings, list) and len(findings) >= 1
                and fx.memory()[1] == before_mem and fx.chapter_state(3) == before_ch,
                "status": res.status_code, "findings": findings[:3] if isinstance(findings, list) else findings,
                "entity_used": name, "memory_unchanged": fx.memory()[1] == before_mem, "chapter_unchanged": fx.chapter_state(3) == before_ch}
    case(cases, "R07", "TC-AI-05 kiểm tra nhất quán: có cảnh báo, không tự sửa", r07)

    def r08() -> Dict[str, Any]:
        paragraph = ("Tiêu Viêm và Hải Ba Đông băng qua thảo nguyên Ô Thản Thành, nơi gió lạnh thổi qua những ngọn đồi phủ tuyết. "
                     "Dược Lão nhắc nhở rằng Dị Hỏa chỉ phục tùng kẻ có ý chí kiên định, và mỗi bước tiến đều phải trả giá. ")
        content = "Chương 4: Hành trình dài\n\n" + (paragraph * 120)
        ch = fx.add_chapter(4, content)
        res = api.call("POST", f"/ai/story-brains/{fx.novel_id}/reanalyse", fx.author,
                       json={"revision_id": ch["revision_id"]}, headers={"Idempotency-Key": f"robust-vi-{uuid.uuid4().hex[:10]}"})
        data = res.json().get("data") if res.status_code in (200, 202) else {}
        # The author's re-analysis is not tracked by extraction-status (that view follows the background outbox);
        # completion = proposals or an entity review appear for this exact revision.
        deadline, mine, reviews = time.time() + 120, [], []
        while time.time() < deadline:
            queue = api.call("GET", f"/ai/story-brains/{fx.novel_id}/review-queue", fx.author).json().get("data", [])
            mine = [q for q in queue if ch["revision_id"] in json.dumps(q)]
            reviews = [r for r in (api.call("GET", f"/ai/story-brains/{fx.novel_id}/entity-reviews", fx.author).json().get("data") or [])
                       if isinstance(r, dict) and str(r.get("revision_id")) == ch["revision_id"]]
            if mine or reviews:
                break
            time.sleep(2)
        text = json.dumps(mine + reviews, ensure_ascii=False)
        names = [n for n in ("Hải Ba Đông", "Ô Thản Thành", "Dược Lão", "Tiêu Viêm") if n in text]
        nfc = unicodedata.normalize("NFC", text) == text
        return {"_ok": res.status_code in (200, 202) and bool(mine or reviews) and bool(names) and nfc,
                "status": res.status_code, "chars": len(content), "response_keys": sorted((data or {}).keys())[:12],
                "proposals_for_revision": len(mine), "entity_reviews_for_revision": len(reviews),
                "vietnamese_names_found": names, "text_is_nfc": nfc}
    case(cases, "R08", "Chương tiếng Việt có dấu, dài ~30.000 ký tự: phân tích lại hoàn tất", r08)

    def r09() -> Dict[str, Any]:
        stack.stop_ai()
        t0 = time.time()
        down = fx.generation(2)
        down_seconds = round(time.time() - t0, 2)
        stack.start_ai()
        up = fx.generation(2)
        job = fx.wait_job(up.json()["data"]["job_id"], ("completed", "failed")) if up.status_code == 202 else {}
        resume = api.call("POST", f"/ai/jobs/{fx.boot_job}/resume", fx.author)
        return {"_ok": down.status_code >= 500 and down_seconds < 10 and up.status_code == 202 and job.get("status") == "completed"
                and resume.status_code < 500,
                "while_down": {"status": down.status_code, "seconds": down_seconds, "code": down.text[:120]},
                "after_restart": {"status": up.status_code, "job": job.get("status")}, "resume_finished_job": resume.status_code}
    case(cases, "R09", "AI service tắt rồi khởi động lại: lỗi nhanh khi tắt, chạy lại được sau đó", r09)

    def r10() -> Dict[str, Any]:
        results = {}
        for mode in ("ok", "503", "hang", "off"):
            stub.set_mode(mode)
            t0 = time.time()
            res = api.call("POST", "/ai/copilot/suggestions", fx.author,
                           json={"novelId": fx.novel_id, "chapterId": fx.chapters[2]["chapter_id"], "instruction": "Gợi ý câu tiếp theo",
                                 "recentText": VI_CH2[-300:]})
            body = res.json() if res.headers.get("content-type", "").startswith("application/json") else {}
            results[mode] = {"status": res.status_code, "seconds": round(time.time() - t0, 2),
                             "code": (body.get("error") or {}).get("code") if isinstance(body.get("error"), dict) else body.get("code"),
                             "reason": ((body.get("error") or {}).get("details") or {}).get("reason") if isinstance(body.get("error"), dict) else None}
        stub.set_mode("ok")
        # SRS TC-AI-06: right after the outages the author can still save the chapter (draft version read first, C04).
        # Chapter 1 is used so the later cases (R11) keep generating on an untouched chapter 2.
        current = api.call("GET", f"/chapters/{fx.chapters[1]['chapter_id']}", fx.author).json().get("data") or {}
        # No draft yet (chapter inserted by the fixture) means version 0 (chapters.service.ts: existingDraft?.version ?? 0).
        version = current.get("draftVersion")
        version = 0 if version is None else int(version)
        save = api.call("PATCH", f"/chapters/{fx.chapters[1]['chapter_id']}", fx.author,
                        json={"content": VI_CH1 + "\nTác giả tự viết tiếp sau khi AI lỗi.", "expectedVersion": version})
        ok = results["ok"]["status"] == 200 and save.status_code == 200 and all(
            results[m]["status"] == 503 and results[m]["code"] == "AI_001" and results[m]["seconds"] < 5 for m in ("503", "hang", "off"))
        return {"_ok": ok, **results, "author_save_after": save.status_code, "draft_version_used": version}
    case(cases, "R10", "TC-AI-04/06 Copilot: gợi ý được; 503, treo, tắt đều trả AI_001 trong 5 giây", r10)

    placeholder = "Đoạn văn tự động bổ sung dựa trên hướng dẫn"

    def provider_failures(local_fallback: Optional[str]) -> Dict[str, Any]:
        """Writing generation while the ai-service's OpenAI-compatible provider answers 503, hangs, or is down."""
        out: Dict[str, Any] = {}
        extra = {"LLM_PROVIDER": "openai", "LLM_BASE_URL": stub.base_url, "OPENAI_API_KEY": "stub-not-a-secret", "LLM_TIMEOUT_SECONDS": "3"}
        if local_fallback is not None:
            extra["LLM_LOCAL_FALLBACK"] = local_fallback
        stack.ai_env_extra.update(extra)
        stack.llm_provider = "openai"
        stack.restart_ai()
        try:
            for mode in ("503", "hang", "off"):
                stub.set_mode(mode)
                before = fx.chapter_state(2)
                t0 = time.time()
                res = fx.generation(2)
                job = fx.wait_job(res.json()["data"]["job_id"], ("completed", "failed"), 120) if res.status_code == 202 else {}
                draft = str(job.get("draft") or (job.get("patch") or {}).get("replacement") or "")
                out[mode] = {"start_status": res.status_code, "job_status": job.get("status") or res.text[:120],
                             "validation": job.get("validation_status"), "seconds": round(time.time() - t0, 1),
                             "error": json.dumps(job.get("error"), ensure_ascii=False)[:160] if job.get("error") else "",
                             "placeholder_draft_offered": placeholder in draft, "chapter_unchanged": fx.chapter_state(2) == before}
        finally:
            stub.set_mode("ok")
            for key in ("LLM_BASE_URL", "OPENAI_API_KEY", "LLM_TIMEOUT_SECONDS", "LLM_LOCAL_FALLBACK"):
                stack.ai_env_extra.pop(key, None)
            stack.ai_env_extra["LLM_PROVIDER"] = "fake"
            stack.llm_provider = "fake"
            stack.restart_ai()
        return out

    def r11a() -> Dict[str, Any]:
        out = provider_failures(None)  # shipped default: LLM_LOCAL_FALLBACK unset (= true)
        # Expected: the author is told the AI is unavailable; no placeholder text offered as a ready-to-accept AI draft.
        ok = all(not v["placeholder_draft_offered"] and v["chapter_unchanged"] and v["seconds"] < 60 for v in out.values())
        return {"_ok": ok, "llm_local_fallback": "mặc định (true)", **out}
    case(cases, "R11a", "LLM của ai-service lỗi, cấu hình mặc định: không đưa văn bản giữ chỗ ra như bản nháp AI", r11a)

    def r11b() -> Dict[str, Any]:
        out = provider_failures("false")
        ok = all(v["job_status"] == "failed" and v["error"] and v["chapter_unchanged"] and v["seconds"] < 60 for v in out.values())
        return {"_ok": ok, "llm_local_fallback": "false", **out}
    case(cases, "R11b", "LLM của ai-service lỗi, tắt dự phòng cục bộ: job thất bại có mã lỗi, chương không đổi", r11b)

    with open(os.path.join(out_dir, "robustness.json"), "w", encoding="utf-8") as handle:
        json.dump({"stack": stack.summary(), "cases": cases}, handle, indent=2, ensure_ascii=False, default=str)
    return cases
