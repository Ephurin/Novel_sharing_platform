"""
SRS acceptance checks (docs/SRS) at API level on a disposable stack.

Every check is keyed by the test-case id in docs/testing/srs-test-cases.md and records PASS or FAIL
with the observed status, error code and timing. Checks that need infrastructure the local stack
does not have (Redis, FCM, OAuth providers, the LLM service, the mobile app) are not executed here;
the catalogue lists them as NOT_IMPLEMENTED or NOT_RUN.

The run uses scripts/e2e_isolated_stack.py: its own PostgreSQL and MongoDB databases, the API and a
production web build on dedicated ports, and the shared development data is never written (its
fingerprint must be unchanged). Windows-only: the stack and browser helpers use taskkill.

Usage (repo root):
  EPHURIN_ALLOW_TEST_DB_MUTATIONS=1 EPHURIN_E2E_DEMO_PASSWORD=... python scripts/run_srs_acceptance_e2e.py
Optional: EPHURIN_E2E_BACKEND_PORT (4314), EPHURIN_E2E_WEB_PORT (5314), EPHURIN_E2E_EVIDENCE_DIR.
Run Docker's dev-mail profile for registration checks. SMTP and inbox default to localhost:1026 and 8026.
Exit codes: 0 every executed check passed, 1 at least one FAIL, 3 REFUSED (nothing was written).
"""

import base64
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Dict, List, Optional, Tuple

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

import httpx
import psycopg
from pymongo import MongoClient

from e2e_isolated_stack import (
    REFUSED_EXIT_CODE,
    IsolatedStack,
    RefusedError,
    config_from_env,
    diff_fingerprints,
    fingerprint_shared,
)

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
READER, READER_B, AUTHOR, ADMIN = "reader04@example.com", "reader05@example.com", "reader03@example.com", "reader02@example.com"
NOVEL_SLUG = "sample-ashenhold-test-story"
FILTER_WORD = "srs-blocked-term"
STRONG_PASSWORD = "Srs-Check-2026"  # throwaway accounts created inside the disposable database only
re_llm = re.compile(r"(ai-copilot|ai-gateway|llm|openai|anthropic|story-brain)", re.I)
# Business rules checked here follow the product-owner decisions D1–D7 of 2026-11-09 (docs/testing/srs-disposition.md):
# first publish needs 2 valid chapters, synopsis >= 50 characters, chapter content >= 500 characters to publish.
POLICY_VERSION = "D1-D7 2026-11-09 (2 chapters, synopsis 50, chapter 500)"
# The stack's API gets a 3-second LLM timeout, so TC-AI-06 checks AI_001 well within 5 seconds.
AI_TIMEOUT_MS = 3000
STUB_SUGGESTION = "Gợi ý SRS: Kael dừng lại trước cổng thành, nhớ lời thề với Elara."


class StubLlmProvider:
    """OpenAI-compatible provider that is unavailable on purpose, so TC-AI-06 sees a real outage.

    mode "error" answers 503, "hang" answers only after the API has given up, and stop() closes the
    port so the next call is refused. The API reaches it through AI_LLM_BASE_URL.
    """

    def __init__(self) -> None:
        self.mode = "error"
        self.requests: List[Dict[str, Any]] = []  # bodies received in "ok" mode (what the API sent to the model)
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802 - http.server naming
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if stub.mode == "ok":
                    # A working OpenAI-compatible model (TC-AI-04): deterministic answer, request kept for inspection.
                    try:
                        stub.requests.append(json.loads(raw or b"{}"))
                    except ValueError:
                        stub.requests.append({})
                    body = json.dumps({"choices": [{"index": 0, "finish_reason": "stop",
                                                    "message": {"role": "assistant", "content": STUB_SUGGESTION}}]}).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if stub.mode == "hang":
                    time.sleep(AI_TIMEOUT_MS / 1000 + 3)
                body = b'{"error":"provider unavailable (SRS acceptance stub)"}'
                try:
                    self.send_response(503)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                except OSError:
                    pass  # the API already aborted the request

            do_GET = do_POST

            def log_message(self, *args: Any) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        self.running = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/v1"

    def stop(self) -> None:
        if self.running:
            self.running = False
            self.server.shutdown()
            self.server.server_close()


class Response:
    def __init__(self, raw: httpx.Response, elapsed_ms: float):
        self.status = raw.status_code
        self.elapsed_ms = round(elapsed_ms, 1)
        self.headers = raw.headers
        try:
            self.json = raw.json()
        except ValueError:
            self.json = {}

    @property
    def data(self) -> Any:
        return self.json.get("data") if isinstance(self.json, dict) else None

    @property
    def code(self) -> Optional[str]:
        error = self.json.get("error") if isinstance(self.json, dict) else None
        return error.get("code") if isinstance(error, dict) else None

    def brief(self) -> str:
        return f"{self.status} {self.code or ''} {self.elapsed_ms}ms".strip()


class Client:
    """One HTTP session per actor; keeps the refresh cookie and the access token."""

    def __init__(self, api: str):
        self.api = api
        self.http = httpx.Client(timeout=30.0)
        self.token: Optional[str] = None
        self.user: Dict[str, Any] = {}

    def call(self, method: str, path: str, body: Any = None, params: Optional[Dict[str, Any]] = None, auth: bool = True,
             headers: Optional[Dict[str, str]] = None) -> Response:
        headers = {**({"Authorization": f"Bearer {self.token}"} if auth and self.token else {}), **(headers or {})}
        started = time.perf_counter()
        raw = self.http.request(method, self.api + path, json=body, params=params, headers=headers)
        return Response(raw, (time.perf_counter() - started) * 1000)

    def login(self, identifier: str, password: str) -> Response:
        response = self.call("POST", "/auth/login", {"identifier": identifier, "password": password}, auth=False)
        if response.status == 200:
            self.token = response.data.get("accessToken")
            self.user = response.data.get("user") or {}
        return response


class Suite:
    def __init__(self, stack: IsolatedStack, password: str, llm: StubLlmProvider):
        self.stack = stack
        self.password = password
        self.llm = llm
        self.results: List[Dict[str, Any]] = []
        self.pg_url = stack.pg_url
        self.mongo_uri = stack.mongo_uri

    # helpers -----------------------------------------------------------------
    def client(self, email: Optional[str] = None, password: Optional[str] = None) -> Client:
        client = Client(self.stack.api_url)
        if email:
            response = client.login(email, password or self.password)
            assert response.status == 200, f"login {email}: {response.brief()}"
        return client

    def sql(self, query: str, params: tuple = ()) -> List[tuple]:
        with psycopg.connect(self.pg_url) as conn:
            with conn.cursor() as cur:
                cur.execute(query, params)
                return cur.fetchall() if cur.description else []

    def mongo(self):
        return MongoClient(self.mongo_uri, serverSelectionTimeoutMS=5000).get_default_database()

    def record(self, tc_id: str, title: str, run: Callable[[], Tuple[bool, Any]]) -> None:
        started = time.time()
        try:
            ok, detail = run()
            status = "PASS" if ok else "FAIL"
        except Exception as error:
            status, detail = "FAIL", f"{type(error).__name__}: {error}"
            traceback.print_exc()
        self.results.append({"id": tc_id, "title": title, "result": status, "detail": detail,
                             "seconds": round(time.time() - started, 2)})
        print(f"  {tc_id:<12} {status:<4} {title} :: {json.dumps(detail, ensure_ascii=False, default=str)[:220]}")

    def wait(self, condition: Callable[[], Any], timeout: float = 40.0, step: float = 1.0) -> Any:
        deadline = time.time() + timeout
        while time.time() < deadline:
            value = condition()
            if value:
                return value
            time.sleep(step)
        return None

    def register_and_verify(self, client: Client, account: Dict[str, str]) -> Response:
        pending = client.call("POST", "/auth/register", account, auth=False)
        assert pending.status == 202, f"registration email: {pending.brief()}"
        inbox = os.environ.get("EPHURIN_E2E_MAILPIT_URL", "http://localhost:8026").rstrip("/")

        def code_from_mail():
            search = httpx.get(f"{inbox}/api/v1/search", params={"query": f"to:{account['email']}"}, timeout=5)
            search.raise_for_status()
            for item in search.json().get("messages", []):
                if item["Subject"] == "Xác nhận tài khoản StoryCraft":
                    message = httpx.get(f"{inbox}/api/v1/message/{item['ID']}", timeout=5)
                    message.raise_for_status()
                    match = re.search(r"Mã dự phòng là (\d{8})", message.json().get("Text", ""))
                    if match:
                        return match.group(1)
            return None

        code = self.wait(code_from_mail, timeout=10, step=0.25)
        assert code, "registration code missing from local test inbox"
        return client.call("POST", "/auth/register/verify", {"registrationId": pending.data["registrationId"], "code": code}, auth=False)

    def new_reader(self, prefix: str) -> Tuple[Client, Dict[str, str]]:
        suffix = uuid.uuid4().hex[:8]
        account = {"email": f"{prefix}_{suffix}@gmail.com", "username": f"{prefix}_{suffix}", "password": STRONG_PASSWORD}
        client = Client(self.stack.api_url)
        response = self.register_and_verify(client, account)
        assert response.status == 201, f"register: {response.brief()}"
        assert client.login(account["email"], account["password"]).status == 200
        return client, account

    # fixture -----------------------------------------------------------------
    def setup(self) -> None:
        self.reader = self.client(READER)
        self.reader_b = self.client(READER_B)
        self.author = self.client(AUTHOR)
        self.admin = self.client(ADMIN)
        self.guest = self.client()
        rows = self.sql("SELECT novel_id, author_id, title FROM novels WHERE slug = %s", (NOVEL_SLUG,))
        self.novel_id, self.author_id, self.novel_title = str(rows[0][0]), str(rows[0][1]), rows[0][2]
        self.free_chapter_id = str(self.sql("SELECT chapter_id FROM chapters WHERE novel_id = %s AND chapter_number = 1", (self.novel_id,))[0][0])
        vip = self.sql("SELECT chapter_id, price_coins FROM chapters WHERE is_vip AND status = 'PUBLISHED' AND deleted_at IS NULL ORDER BY chapter_number LIMIT 1")
        self.vip_chapter_id, self.vip_price = (str(vip[0][0]), int(vip[0][1])) if vip else (None, 0)
        self.sql("INSERT INTO content_filter_rules (name, pattern, category, severity) VALUES ('SRS acceptance', %s, 'TEST', 'HIGH')", (FILTER_WORD,))

    # AUTH --------------------------------------------------------------------
    def auth_cases(self) -> None:
        suffix = uuid.uuid4().hex[:8]
        account = {"email": f"srs_new_{suffix}@gmail.com", "username": f"srs_new_{suffix}", "password": STRONG_PASSWORD}
        fresh = Client(self.stack.api_url)

        def register_valid():
            response = self.register_and_verify(fresh, account)
            row = self.sql("SELECT role, password_hash FROM users WHERE email = %s", (account["email"],))
            hashed = bool(row) and row[0][1].startswith(("$2", "$argon2"))
            return response.status == 201 and row and row[0][0] == "READER" and hashed, {
                "response": response.brief(), "role": row[0][0] if row else None, "password_hashed": hashed}
        self.record("TC-AUTH-01", "Xác nhận email tạo tài khoản READER, mật khẩu được băm", register_valid)

        def invalid_email():
            response = fresh.call("POST", "/auth/register", {**account, "email": "not-an-email", "username": f"x{suffix}"}, auth=False)
            return response.status == 400 and response.code == "AUTH_001", {"response": response.brief(), "srs_code": "AUTH_001"}
        self.record("TC-AUTH-02", "Email sai định dạng trả AUTH_001", invalid_email)

        def weak_password():
            response = fresh.call("POST", "/auth/register", {"email": f"w{suffix}@gmail.com", "username": f"w{suffix}", "password": "short"}, auth=False)
            return response.status == 400, {"response": response.brief()}
        self.record("TC-AUTH-03", "Mật khẩu yếu bị từ chối", weak_password)

        def duplicate_username():
            response = fresh.call("POST", "/auth/register", {**account, "email": f"d{suffix}@gmail.com"}, auth=False)
            return response.code == "USER_004", {"response": response.brief(), "srs_code": "USER_004"}
        self.record("TC-AUTH-04", "Trùng username trả USER_004", duplicate_username)

        def duplicate_email():
            response = fresh.call("POST", "/auth/register", {**account, "username": f"e{suffix}"}, auth=False)
            return 400 <= response.status < 500, {"response": response.brief()}
        self.record("TC-AUTH-05", "Trùng email bị từ chối", duplicate_email)

        def login_valid():
            client = Client(self.stack.api_url)
            response = client.login(account["email"], account["password"])
            cookie = response.headers.get("set-cookie", "")
            payload = json.loads(base64.urlsafe_b64decode(client.token.split(".")[1] + "==")) if client.token else {}
            ttl = payload.get("exp", 0) - payload.get("iat", 0)
            return response.status == 200 and "httponly" in cookie.lower() and ttl == 3600, {
                "response": response.brief(), "refresh_cookie_httponly": "httponly" in cookie.lower(), "access_ttl_seconds": ttl}
        self.record("TC-AUTH-06", "Đăng nhập trả access token 1 giờ và refresh token trong HttpOnly cookie", login_valid)

        def wrong_password():
            response = Client(self.stack.api_url).call("POST", "/auth/login", {"identifier": account["email"], "password": "Wrong-Pass-1"}, auth=False)
            return response.status == 401 and response.code == "AUTH_003", {"response": response.brief()}
        self.record("TC-AUTH-07", "Sai mật khẩu trả AUTH_003", wrong_password)

        def locked_account():
            user_id = str(self.sql("SELECT user_id FROM users WHERE email = %s", (account["email"],))[0][0])
            lock = self.admin.call("PATCH", f"/admin/users/{user_id}/lock", {"reason": "SRS acceptance"})
            response = Client(self.stack.api_url).call("POST", "/auth/login", {"identifier": account["email"], "password": account["password"]}, auth=False)
            unlock = self.admin.call("PATCH", f"/admin/users/{user_id}/unlock", {"reason": "SRS acceptance"})
            return response.code == "AUTH_004", {"lock": lock.brief(), "login": response.brief(), "unlock": unlock.brief()}
        self.record("TC-AUTH-08", "Tài khoản bị khoá đăng nhập trả AUTH_004", locked_account)

        def refresh_token():
            client, own = self.new_reader("srs_refresh")  # own account: TC-AUTH-08 locks the shared one
            client = Client(self.stack.api_url)
            login = client.login(own["email"], own["password"])
            cookie = login.headers.get("set-cookie", "").lower()
            max_age = next((int(part.split("=")[1]) for part in cookie.replace(",", ";").split(";") if part.strip().startswith("max-age=")), None)
            refreshed = client.call("POST", "/auth/refresh-token", auth=False)
            return refreshed.status == 200 and bool((refreshed.data or {}).get("accessToken")) and max_age == 7 * 24 * 3600, {
                "refresh": refreshed.brief(), "cookie_max_age": max_age}
        self.record("TC-AUTH-10", "Refresh token 7 ngày cấp lại access token", refresh_token)

        def rbac_admin_api():
            response = self.reader.call("GET", "/admin/users")
            return response.status == 403 and response.code == "AUTH_008", {"response": response.brief()}
        self.record("TC-AUTH-11", "Độc giả gọi API admin bị chặn AUTH_008", rbac_admin_api)

    # READING -----------------------------------------------------------------
    def reading_cases(self) -> None:
        def search_keyword():
            response = self.guest.call("GET", "/reading/search", params={"q": "Ashenhold"})
            titles = [item.get("title") for item in response.data or []]
            return response.status == 200 and self.novel_title in titles, {"response": response.brief(), "titles": titles[:5]}
        self.record("TC-READ-05", "Tìm theo từ khoá trả đúng truyện", search_keyword)

        def search_filter_only():
            genre = (self.guest.call("GET", f"/reading/novels/{self.novel_id}").data or {}).get("genre")
            response = self.guest.call("GET", "/reading/search", params={"genre": genre})
            genres = {item.get("genre") for item in response.data or []}
            return response.status == 200 and bool(response.data) and genres == {genre}, {"genre": genre, "response": response.brief(), "result_genres": sorted(map(str, genres))}
        self.record("TC-READ-06", "Lọc theo thể loại không cần từ khoá", search_filter_only)

        def search_empty():
            response = self.guest.call("GET", "/reading/search", params={"q": f"zz-no-match-{uuid.uuid4().hex[:6]}"})
            return response.status == 200 and response.data == [], {"response": response.brief(), "items": len(response.data or [])}
        self.record("TC-READ-07", "Không có kết quả trả danh sách rỗng, không lỗi", search_empty)

        def search_latency():
            samples = [self.guest.call("GET", "/reading/search", params={"q": "Story"}).elapsed_ms for _ in range(5)]
            return max(samples) < 2000, {"samples_ms": samples, "median_ms": statistics.median(samples)}
        self.record("TC-READ-08", "Tìm kiếm phản hồi dưới 2 giây (local)", search_latency)

        def history_sync():
            chapter2 = str(self.sql("SELECT chapter_id FROM chapters WHERE novel_id = %s AND chapter_number = 2", (self.novel_id,))[0][0])
            put = self.reader.call("PUT", "/reading/history/me", {"novelId": self.novel_id, "chapterId": chapter2, "paragraphIndex": 3, "pageOffset": 0.4})
            get = self.reader.call("GET", f"/reading/history/me/{self.novel_id}")
            got = (get.data or {}).get("chapterId")
            return put.status == 200 and got == chapter2, {"put": put.brief(), "get": get.brief(), "chapterId": got}
        self.record("TC-READ-09", "Đồng bộ vị trí đọc và đọc lại đúng chương", history_sync)

        def history_requires_login():
            response = self.guest.call("GET", "/reading/history/me")
            return response.status == 401, {"response": response.brief()}
        self.record("TC-READ-10", "Lịch sử đọc yêu cầu đăng nhập", history_requires_login)

        def chapter_latency():
            samples = [self.guest.call("GET", f"/reading/chapters/{self.free_chapter_id}").elapsed_ms for _ in range(5)]
            return max(samples) < 2000, {"samples_ms": samples}
        self.record("TC-READ-13", "Trang đọc chương phản hồi dưới 2 giây (local)", chapter_latency)

        def preferences_scoped():
            self.reader.call("PUT", "/reading/preferences/me", {"fontFamily": "Georgia", "fontSize": 22, "background": "SEPIA", "lineHeight": 2})
            other = self.reader_b.call("GET", "/reading/preferences/me")
            return other.status == 200 and (other.data or {}).get("fontSize") != 22, {"other_reader": other.data}
        self.record("TC-READ-14", "Tùy chỉnh đọc tách riêng từng người dùng", preferences_scoped)

    # SOCIAL / COMMENTS / MODERATION -----------------------------------------
    def social_cases(self) -> None:
        def like_count():
            before = self.sql("SELECT likes_count FROM novels WHERE novel_id = %s", (self.novel_id,))[0][0]
            like = self.reader_b.call("POST", f"/novels/{self.novel_id}/likes")
            after_like = self.sql("SELECT likes_count FROM novels WHERE novel_id = %s", (self.novel_id,))[0][0]
            duplicate = self.reader_b.call("POST", f"/novels/{self.novel_id}/likes")
            unlike = self.reader_b.call("DELETE", f"/novels/{self.novel_id}/likes/me")
            after_unlike = self.sql("SELECT likes_count FROM novels WHERE novel_id = %s", (self.novel_id,))[0][0]
            ok = like.status == 200 and after_like == before + 1 and duplicate.status == 409 and after_unlike == before
            return ok, {"before": before, "after_like": after_like, "duplicate": duplicate.brief(), "after_unlike": after_unlike}
        self.record("TC-SOC-09", "Like tăng likesCount, like trùng trả 409, bỏ like giảm lại", like_count)

        def flagged_comment_pending():
            response = self.reader.call("POST", f"/chapters/{self.free_chapter_id}/comments", {"content": f"Bình luận có {FILTER_WORD} cần duyệt"})
            data = response.data or {}
            self.flagged_comment = data
            public = self.guest.call("GET", f"/chapters/{self.free_chapter_id}/comments")
            hidden = all(item.get("commentId") != data.get("commentId") for item in public.data or [])
            return data.get("status") == "PENDING_MODERATION" and bool(data.get("moderationReviewId")) and hidden, {
                "create": response.brief(), "status": data.get("status"), "review": data.get("moderationReviewId"), "hidden_from_guest": hidden}
        self.record("TC-SOC-02", "Bình luận dính từ khoá chờ duyệt, khách không thấy", flagged_comment_pending)

        def admin_approves_comment():
            review_id = self.flagged_comment.get("moderationReviewId")
            resolve = self.admin.call("POST", f"/admin/moderation/reviews/{review_id}/resolve", {"decision": "APPROVED", "reason": "SRS acceptance"})
            public = self.guest.call("GET", f"/chapters/{self.free_chapter_id}/comments")
            visible = any(item.get("commentId") == self.flagged_comment.get("commentId") for item in public.data or [])
            again = self.admin.call("POST", f"/admin/moderation/reviews/{review_id}/resolve", {"decision": "REJECTED", "reason": "late"})
            self.stale_resolve = again
            return resolve.status == 200 and visible, {"resolve": resolve.brief(), "visible_to_guest": visible}
        self.record("TC-SOC-03", "Admin duyệt bình luận thì bình luận hiển thị công khai", admin_approves_comment)

        def admin_rejects_comment():
            created = self.reader.call("POST", f"/chapters/{self.free_chapter_id}/comments", {"content": f"Lần hai {FILTER_WORD}"}).data or {}
            resolve = self.admin.call("POST", f"/admin/moderation/reviews/{created.get('moderationReviewId')}/resolve", {"decision": "REJECTED", "reason": "SRS acceptance"})
            comments = self.mongo()["comments"]
            doc = comments.find_one({"commentId": created.get("commentId")}) or comments.find_one({"_id": created.get("commentId")}) or {}
            own_view = self.reader.call("GET", f"/chapters/{self.free_chapter_id}/comments")
            own_status = next((item.get("status") for item in own_view.data or [] if item.get("commentId") == created.get("commentId")), None)
            public = self.guest.call("GET", f"/chapters/{self.free_chapter_id}/comments")
            hidden = all(item.get("commentId") != created.get("commentId") for item in public.data or [])
            status = doc.get("status") or own_status
            return resolve.status == 200 and status == "REJECTED" and hidden, {
                "resolve": resolve.brief(), "db_status": doc.get("status"), "author_view_status": own_status, "hidden_from_guest": hidden}
        self.record("TC-SOC-04", "Admin từ chối bình luận thì bình luận bị ẩn (REJECTED)", admin_rejects_comment)

        def foreign_comment_edit():
            created = self.reader.call("POST", f"/chapters/{self.free_chapter_id}/comments", {"content": "Bình luận sạch của reader04"}).data or {}
            edit = self.reader_b.call("PATCH", f"/comments/{created.get('commentId')}", {"content": "sửa trộm"})
            delete = self.reader_b.call("DELETE", f"/comments/{created.get('commentId')}")
            return edit.status == 403 and delete.status == 403, {"edit": edit.brief(), "delete": delete.brief()}
        self.record("TC-SOC-06", "Không sửa/xoá được bình luận của người khác", foreign_comment_edit)

        def anonymous_comment():
            response = self.guest.call("POST", f"/chapters/{self.free_chapter_id}/comments", {"content": "khách"})
            return response.status == 401, {"response": response.brief()}
        self.record("TC-SOC-07", "Khách không bình luận được (401)", anonymous_comment)

        def follow_author():
            follow = self.reader_b.call("POST", f"/authors/{self.author_id}/follow")
            rows = self.sql("SELECT count(*) FROM follows WHERE follower_id = %s AND author_id = %s", (self.reader_b.user.get("userId"), self.author_id))[0][0]
            count = self.guest.call("GET", f"/authors/{self.author_id}/followers/count")
            return follow.status == 200 and rows == 1, {"follow": follow.brief(), "db_rows": rows, "followers": count.data}
        self.record("TC-SOC-11", "Theo dõi tác giả ghi quan hệ follow", follow_author)

    def moderation_cases(self) -> None:
        def report_creates_review():
            response = self.reader.call("POST", "/reports", {"targetType": "CHAPTER", "targetId": self.free_chapter_id, "reason": "Nội dung vi phạm"})
            self.report = response.data or {}
            return response.status in (200, 201) and bool(self.report.get("moderationReviewId") or self.report.get("reviewId")), {"response": response.brief(), "data": self.report}
        self.record("TC-MOD-02", "Báo cáo kèm lý do tạo USER_REPORT và review", report_creates_review)

        def report_without_reason():
            response = self.reader.call("POST", "/reports", {"targetType": "CHAPTER", "targetId": self.free_chapter_id, "reason": ""})
            return response.status == 400, {"response": response.brief()}
        self.record("TC-MOD-03", "Báo cáo thiếu lý do bị từ chối", report_without_reason)

        def report_missing_target():
            response = self.reader.call("POST", "/reports", {"targetType": "CHAPTER", "targetId": str(uuid.uuid4()), "reason": "không tồn tại"})
            return response.status == 404, {"response": response.brief()}
        self.record("TC-MOD-04", "Báo cáo đối tượng không tồn tại bị từ chối", report_missing_target)

        def second_report_links():
            response = self.reader_b.call("POST", "/reports", {"targetType": "CHAPTER", "targetId": self.free_chapter_id, "reason": "Báo cáo thứ hai"})
            first = self.report.get("moderationReviewId") or self.report.get("reviewId")
            second = (response.data or {}).get("moderationReviewId") or (response.data or {}).get("reviewId")
            return response.status in (200, 201) and first == second, {"first_review": first, "second_review": second}
        self.record("TC-MOD-05", "Báo cáo thứ hai gắn vào review đang mở", second_report_links)

        def admin_filters_queue():
            response = self.admin.call("GET", "/admin/moderation/reviews", params={"status": "PENDING", "source": "USER_REPORT"})
            first = self.report.get("moderationReviewId") or self.report.get("reviewId")
            ids = [item.get("reviewId") for item in response.data or []]
            return response.status == 200 and first in ids, {"response": response.brief(), "found": first in ids}
        self.record("TC-MOD-06", "Admin lọc hàng đợi theo trạng thái và nguồn", admin_filters_queue)

        def stale_decision():
            response = getattr(self, "stale_resolve", None)
            return response is not None and response.status == 409, {"second_resolve": response.brief() if response else None}
        self.record("TC-MOD-07", "Quyết định lần hai trên review đã xử lý bị từ chối", stale_decision)

        def reader_cannot_moderate():
            response = self.reader.call("GET", "/admin/moderation/reviews")
            return response.status == 403, {"response": response.brief()}
        self.record("TC-MOD-08", "Độc giả không vào được hàng đợi kiểm duyệt", reader_cannot_moderate)

        def no_llm_in_moderation():
            folder = os.path.join(REPO_ROOT, "backend", "src", "modules", "content-control")
            offenders = []
            for name in sorted(os.listdir(folder)):
                if name.endswith(".ts") and ".test." not in name:
                    with open(os.path.join(folder, name), encoding="utf-8") as handle:
                        for line in handle:
                            if line.lstrip().startswith("import") and re_llm.search(line):
                                offenders.append(f"{name}: {line.strip()}")
            return not offenders, {"files_scanned": "backend/src/modules/content-control/*.ts", "ai_imports": offenders}
        self.record("TC-MOD-10", "Luồng kiểm duyệt không gọi AI/LLM (quét import)", no_llm_in_moderation)

    # NOVELS / CHAPTERS -------------------------------------------------------
    def novel_cases(self) -> None:
        synopsis = "Tóm tắt kiểm thử SRS. " * 30  # well above the 50-character minimum (D3)

        def create_novel():
            response = self.author.call("POST", "/novels", {"title": f"SRS Novel {uuid.uuid4().hex[:6]}", "synopsis": synopsis, "genre": "Fantasy", "tags": []})
            self.test_novel = response.data or {}
            return response.status in (200, 201) and self.test_novel.get("status") == "DRAFT", {"response": response.brief(), "status": self.test_novel.get("status")}
        self.record("TC-NOV-01", "Tác giả tạo truyện mới ở trạng thái DRAFT", create_novel)

        def title_255():
            response = self.author.call("POST", "/novels", {"title": "T" * 255, "synopsis": synopsis, "genre": "Fantasy", "tags": []})
            return 400 <= response.status < 500, {"response": response.brief(), "srs": "tiêu đề phải < 255 ký tự"}
        self.record("TC-NOV-02", "Tiêu đề 255 ký tự bị từ chối", title_255)

        def synopsis_short():
            # D3 (product owner, 2026-11-09): synopsis >= 50 characters after trimming.
            below = self.author.call("POST", "/novels", {"title": "Short synopsis", "synopsis": "x" * 49, "genre": "Fantasy", "tags": []})
            blank = self.author.call("POST", "/novels", {"title": "Blank synopsis", "synopsis": " " * 80, "genre": "Fantasy", "tags": []})
            at_min = self.author.call("POST", "/novels", {"title": f"Min synopsis {uuid.uuid4().hex[:6]}", "synopsis": "x" * 50, "genre": "Fantasy", "tags": []})
            ok = 400 <= below.status < 500 and 400 <= blank.status < 500 and at_min.status in (200, 201)
            return ok, {"49_chars": below.brief(), "blank": blank.brief(), "50_chars": at_min.brief(), "srs": "tóm tắt phải >= 50 ký tự (D3)"}
        self.record("TC-NOV-03", "Tóm tắt dưới 50 ký tự (hoặc chỉ có khoảng trắng) bị từ chối, đúng 50 ký tự được nhận", synopsis_short)

        novel_id = (getattr(self, "test_novel", {}) or {}).get("novelId")

        def chapter_title_100():
            response = self.author.call("POST", f"/novels/{novel_id}/chapters", {"title": "C" * 100, "content": "x" * 600})
            return 400 <= response.status < 500, {"response": response.brief(), "srs": "tiêu đề chương phải < 100 ký tự"}
        self.record("TC-NOV-05", "Tiêu đề chương 100 ký tự bị từ chối", chapter_title_100)

        long_text = "Nội dung chương đủ dài dùng cho kiểm thử theo SRS. " * 15  # > 500 characters
        final_states = ("PUBLISHED", "PENDING_MODERATION", "REJECTED")

        def chapter_status(chapter_id: Optional[str]) -> Optional[str]:
            return (self.sql("SELECT status FROM chapters WHERE chapter_id = %s", (chapter_id,)) or [[None]])[0][0] if chapter_id else None

        def novel_status(target: Optional[str]) -> Optional[str]:
            return (self.sql("SELECT status FROM novels WHERE novel_id = %s", (target,)) or [[None]])[0][0] if target else None

        def approve_review(target_id: str) -> Optional[Response]:
            review = self.sql("SELECT review_id FROM moderation_reviews WHERE target_id = %s AND status = 'PENDING' ORDER BY created_at DESC LIMIT 1", (target_id,))
            if not review:
                return None
            return self.admin.call("POST", f"/admin/moderation/reviews/{review[0][0]}/resolve", {"decision": "APPROVED", "reason": "SRS acceptance"})

        def submit_chapter(target_novel: str, title: str, content: str) -> Tuple[Response, Optional[str], Optional[str]]:
            created = self.author.call("POST", f"/novels/{target_novel}/chapters", {"title": title, "content": content})
            chapter_id = (created.data or {}).get("chapterId")
            submit = self.author.call("POST", f"/chapters/{chapter_id}/submit-publish")
            status = self.wait(lambda: (lambda s: s if s in final_states else None)(chapter_status(chapter_id)), timeout=20) or chapter_status(chapter_id)
            return submit, chapter_id, status

        def publish_below_minimum():
            # D2 (product owner, 2026-11-09): two valid chapters; an ARCHIVED chapter does not count.
            self.author.call("POST", f"/novels/{novel_id}/chapters", {"title": "Chương 1", "content": long_text})
            second = self.author.call("POST", f"/novels/{novel_id}/chapters", {"title": "Chương 2", "content": long_text})
            archived = self.author.call("POST", f"/chapters/{(second.data or {}).get('chapterId')}/archive", {})
            counts = self.sql("SELECT status, count(*) FROM chapters WHERE novel_id = %s AND deleted_at IS NULL GROUP BY status", (novel_id,))
            submit = self.author.call("POST", f"/novels/{novel_id}/submit-publish")
            time.sleep(2)
            status = novel_status(novel_id)
            ok = submit.status == 422 and submit.code == "VALIDATION_002" and status != "PUBLISHED" and archived.status in (200, 204)
            return ok, {"submit": submit.brief(), "novel_status": status, "chapters_by_status": {str(s): n for s, n in counts},
                        "archive": archived.brief(), "srs": "cần >= 2 chương hợp lệ trước khi xuất bản (D2); chương ARCHIVED không tính"}
        self.record("TC-NOV-04", "Truyện có 1 chương hợp lệ + 1 chương đã lưu trữ không gửi xuất bản được", publish_below_minimum)

        def publish_novel_with_two():
            self.pipeline_title = f"SRS Pipeline {uuid.uuid4().hex[:6]}"
            created = self.author.call("POST", "/novels", {"title": self.pipeline_title, "synopsis": synopsis, "genre": "Fantasy", "tags": []})
            self.pipeline_novel = (created.data or {}).get("novelId")
            for index in range(1, 3):
                self.author.call("POST", f"/novels/{self.pipeline_novel}/chapters", {"title": f"Chương {index}", "content": long_text})
            submit = self.author.call("POST", f"/novels/{self.pipeline_novel}/submit-publish")
            status = self.wait(lambda: (lambda s: s if s in final_states else None)(novel_status(self.pipeline_novel)), timeout=20) or novel_status(self.pipeline_novel)
            approved = None
            if status == "PENDING_MODERATION":
                approved = approve_review(self.pipeline_novel)
                status = self.wait(lambda: (lambda s: s if s == "PUBLISHED" else None)(novel_status(self.pipeline_novel)), timeout=20) or novel_status(self.pipeline_novel)
            public = self.guest.call("GET", f"/reading/novels/{self.pipeline_novel}")
            return status == "PUBLISHED" and public.status == 200, {
                "submit": submit.brief(), "final_status": status, "admin_approval": approved.brief() if approved else None, "public_detail": public.brief()}
        self.record("TC-NOV-14", "Truyện đủ 2 chương hợp lệ gửi duyệt thì được xuất bản công khai", publish_novel_with_two)

        pipeline = getattr(self, "pipeline_novel", None)

        def short_chapter_publish():
            submit, chapter_id, status = submit_chapter(pipeline, "Chương ngắn", "Nội dung quá ngắn.")
            return status != "PUBLISHED", {"submit": submit.brief(), "final_status": status, "srs": "nội dung chương phải >= 500 ký tự"}
        self.record("TC-NOV-06", "Chương dưới 500 ký tự không được xuất bản", short_chapter_publish)

        def clean_chapter_publish():
            submit, chapter_id, status = submit_chapter(pipeline, "Chương sạch", long_text)
            self.clean_chapter_id = chapter_id
            hidden = self.guest.call("GET", f"/reading/chapters/{chapter_id}")
            approved = approve_review(chapter_id) if status == "PENDING_MODERATION" else None
            final_status = chapter_status(chapter_id)
            public = self.guest.call("GET", f"/reading/chapters/{chapter_id}")
            ok = status == "PENDING_MODERATION" and hidden.status == 404 and approved and approved.status == 200
            return bool(ok and final_status == "PUBLISHED" and public.status == 200), {
                "submit": submit.brief(), "pending_status": status, "final_status": final_status,
                "admin_approval": approved.brief() if approved else None, "guest_read": public.brief()}
        self.record("TC-NOV-07", "Chương hợp lệ chỉ công khai sau khi admin duyệt", clean_chapter_publish)

        def flagged_chapter_pending():
            submit, chapter_id, status = submit_chapter(pipeline, "Chương cần duyệt", f"Nội dung có {FILTER_WORD}. " + long_text)
            self.flagged_chapter_id = chapter_id
            hidden = self.guest.call("GET", f"/reading/chapters/{chapter_id}")
            return status == "PENDING_MODERATION" and hidden.status != 200, {"submit": submit.brief(), "final_status": status, "guest_read": hidden.brief()}
        self.record("TC-NOV-08", "Chương dính từ khoá chuyển sang chờ duyệt, chưa công khai", flagged_chapter_pending)

        def admin_approves_chapter():
            resolve = approve_review(getattr(self, "flagged_chapter_id", "") or "")
            if resolve is None:
                return False, {"error": "no pending moderation review for the flagged chapter"}
            status = self.wait(lambda: (lambda s: s if s == "PUBLISHED" else None)(chapter_status(self.flagged_chapter_id)), timeout=20) or chapter_status(self.flagged_chapter_id)
            return resolve.status == 200 and status == "PUBLISHED", {"resolve": resolve.brief(), "final_status": status}
        self.record("TC-NOV-09", "Admin duyệt chương chờ duyệt thì chương được xuất bản", admin_approves_chapter)

        def admin_rejects_chapter():
            submit, chapter_id, status = submit_chapter(pipeline, "Chương bị từ chối", f"Đoạn có {FILTER_WORD}. " + long_text)
            review = self.sql("SELECT review_id FROM moderation_reviews WHERE target_id = %s AND status = 'PENDING' ORDER BY created_at DESC LIMIT 1", (chapter_id,))
            if not review:
                return False, {"submit": submit.brief(), "status": status, "error": "no pending review"}
            reason = f"Lý do SRS {uuid.uuid4().hex[:6]}"
            resolve = self.admin.call("POST", f"/admin/moderation/reviews/{review[0][0]}/resolve", {"decision": "REJECTED", "reason": reason})
            final = chapter_status(chapter_id)
            notified = self.wait(lambda: [item for item in (self.author.call("GET", "/notifications").data or []) if reason in json.dumps(item, ensure_ascii=False)], timeout=20)
            return resolve.status == 200 and final != "PUBLISHED" and bool(notified), {"resolve": resolve.brief(), "final_status": final, "author_got_reason": bool(notified)}
        self.record("TC-NOV-10", "Admin từ chối chương thì chương không công khai và tác giả nhận lý do", admin_rejects_chapter)

        def guest_vip_locked():
            if not self.vip_chapter_id:
                return False, {"error": "seed has no published VIP chapter"}
            response = self.guest.call("GET", f"/reading/chapters/{self.vip_chapter_id}")
            content = (response.data or {}).get("content") if isinstance(response.data, dict) else None
            return response.status in (401, 402, 403) or not content, {"response": response.brief(), "content_returned": bool(content)}
        self.record("TC-NOV-12", "Khách không đọc được nội dung chương VIP", guest_vip_locked)

        def reader_cannot_create_novel():
            response = self.reader.call("POST", "/novels", {"title": "Reader novel", "synopsis": synopsis, "genre": "Fantasy", "tags": []})
            return response.status == 403, {"response": response.brief(), "srs": "ma trận quyền: Reader không tạo truyện"}
        self.record("TC-NOV-13", "Độc giả không tạo được truyện", reader_cannot_create_novel)

        def follower_notified():
            if not getattr(self, "clean_chapter_id", None):
                return False, {"error": "no published chapter from TC-NOV-07"}
            notifications = self.wait(lambda: [item for item in (self.reader_b.call("GET", "/notifications").data or [])
                                               if self.clean_chapter_id in json.dumps(item, default=str) or "chương mới" in json.dumps(item, ensure_ascii=False).lower()], timeout=20)
            return bool(notifications), {"follower_notifications": len(notifications or [])}
        self.record("TC-SOC-12", "Người theo dõi nhận thông báo khi tác giả đăng chương mới", follower_notified)

        def draft_not_blocked():
            created = self.author.call("POST", f"/novels/{novel_id}/chapters", {"title": "Nháp có từ khoá", "content": f"Nháp chứa {FILTER_WORD}"})
            return created.status in (200, 201), {"response": created.brief()}
        self.record("TC-MOD-09", "Lưu nháp chứa từ khoá không bị chặn", draft_not_blocked)

    # WALLET ------------------------------------------------------------------
    def wallet_cases(self) -> None:
        def balance(client: Client) -> Tuple[int, int]:
            data = client.call("GET", "/wallet/me").data or {}
            return int(data.get("coinsBalance", 0)), int(data.get("lockedCoins", 0))

        def deposit(client: Client, code: str = "COIN_500") -> Tuple[Response, Response]:
            session = client.call("POST", "/wallet/deposit-sessions", {"packageCode": code})
            session_id = (session.data or {}).get("depositSessionId")
            confirm = client.call("POST", "/wallet/mock-webhook/deposit-success", {"depositSessionId": session_id, "mockResult": "SUCCESS"})
            return session, confirm

        def packages():
            response = self.guest.call("GET", "/wallet/deposit-packages")
            codes = sorted(item.get("code") for item in response.data or [])
            return codes == ["COIN_100", "COIN_1000", "COIN_500", "COIN_5000"], {"codes": codes}
        self.record("TC-PAY-01", "Hiển thị các gói nạp", packages)

        def deposit_success():
            before, _ = balance(self.reader)
            session, confirm = deposit(self.reader)
            after, _ = balance(self.reader)
            tx = self.reader.call("GET", "/wallet/transactions", params={"type": "DEPOSIT", "status": "SUCCESS"})
            return confirm.status == 200 and after == before + 500 and bool(tx.data), {"before": before, "after": after, "confirm": confirm.brief()}
        self.record("TC-PAY-02", "Nạp thành công cộng Coin và ghi giao dịch DEPOSIT SUCCESS", deposit_success)

        def deposit_unconfirmed():
            before, _ = balance(self.reader)
            session = self.reader.call("POST", "/wallet/deposit-sessions", {"packageCode": "COIN_100"})
            after, _ = balance(self.reader)
            return session.status in (200, 201) and after == before, {"before": before, "after": after}
        self.record("TC-PAY-03", "Phiên nạp chưa xác nhận (huỷ) không cộng Coin", deposit_unconfirmed)

        def unlock_vip():
            if not self.vip_chapter_id:
                return False, {"error": "seed has no published VIP chapter"}
            reader_before, _ = balance(self.reader)
            author_before, _ = balance(self.author)
            response = self.reader.call("POST", f"/chapters/{self.vip_chapter_id}/unlock")
            reader_after, _ = balance(self.reader)
            author_after, _ = balance(self.author)
            read = self.reader.call("GET", f"/reading/chapters/{self.vip_chapter_id}")
            content = (read.data or {}).get("content") if isinstance(read.data, dict) else None
            ok = response.status == 200 and reader_after == reader_before - self.vip_price and author_after > author_before and bool(content)
            return ok, {"unlock": response.brief(), "price": self.vip_price, "reader": [reader_before, reader_after], "author": [author_before, author_after], "content_after_unlock": bool(content)}
        self.record("TC-PAY-04", "Mở khoá VIP trừ Coin độc giả, cộng tác giả, mở nội dung", unlock_vip)

        def unlock_insufficient():
            if not self.vip_chapter_id:
                return False, {"error": "seed has no published VIP chapter"}
            poor, _ = self.new_reader("srs_poor")
            before, _ = balance(poor)
            response = poor.call("POST", f"/chapters/{self.vip_chapter_id}/unlock")
            after, _ = balance(poor)
            return 400 <= response.status < 500 and after == before, {"response": response.brief(), "balance": [before, after]}
        self.record("TC-PAY-05", "Không đủ Coin thì không mở khoá được và không trừ tiền", unlock_insufficient)

        def unlock_rollback():
            # Fault injection in the disposable database: the last write of an unlock (chapter_unlocks) fails for one
            # reader, after the debit, the author credit and the transaction row were already written in the same
            # transaction. Everything must roll back; without the fault the same unlock then succeeds.
            if not self.vip_chapter_id:
                return False, {"error": "seed has no published VIP chapter"}
            buyer, account = self.new_reader("srs_rollback")
            _, confirm = deposit(buyer)
            buyer_id = str(self.sql("SELECT user_id FROM users WHERE email = %s", (account["email"],))[0][0])
            wallet_id = str(self.sql("SELECT wallet_id FROM wallets WHERE user_id = %s", (buyer_id,))[0][0])
            self.sql("""CREATE OR REPLACE FUNCTION srs_fail_unlock() RETURNS trigger AS $$
                        BEGIN IF NEW.user_id = '%s'::uuid THEN RAISE EXCEPTION 'SRS injected failure'; END IF; RETURN NEW; END
                        $$ LANGUAGE plpgsql""" % buyer_id)
            self.sql("CREATE TRIGGER srs_fail_unlock BEFORE INSERT ON chapter_unlocks FOR EACH ROW EXECUTE FUNCTION srs_fail_unlock()")
            try:
                buyer_before, author_before = balance(buyer), balance(self.author)
                tx_before = self.sql("SELECT count(*) FROM transactions WHERE wallet_id = %s OR counterparty_wallet_id = %s", (wallet_id, wallet_id))[0][0]
                failed = buyer.call("POST", f"/chapters/{self.vip_chapter_id}/unlock")
                buyer_after, author_after = balance(buyer), balance(self.author)
                tx_after = self.sql("SELECT count(*) FROM transactions WHERE wallet_id = %s OR counterparty_wallet_id = %s", (wallet_id, wallet_id))[0][0]
                unlocks = self.sql("SELECT count(*) FROM chapter_unlocks WHERE user_id = %s", (buyer_id,))[0][0]
            finally:
                self.sql("DROP TRIGGER IF EXISTS srs_fail_unlock ON chapter_unlocks")
                self.sql("DROP FUNCTION IF EXISTS srs_fail_unlock()")
            retry = buyer.call("POST", f"/chapters/{self.vip_chapter_id}/unlock")
            buyer_retry = balance(buyer)[0]
            ok = (confirm.status == 200 and failed.status >= 500 and buyer_after == buyer_before and author_after == author_before
                  and tx_after == tx_before and unlocks == 0 and retry.status == 200 and buyer_retry == buyer_before[0] - self.vip_price)
            return ok, {"injected_failure": failed.brief(), "buyer": [buyer_before[0], buyer_after[0]], "author": [author_before[0], author_after[0]],
                        "transactions": [tx_before, tx_after], "unlock_rows": unlocks, "retry_without_fault": retry.brief(),
                        "buyer_after_retry": buyer_retry}
        self.record("TC-PAY-06", "Lỗi giữa giao dịch mở khoá: rollback toàn bộ, số dư hai bên không đổi; bỏ lỗi thì mở khoá được", unlock_rollback)

        def donate_success():
            reader_before, _ = balance(self.reader)
            author_before, _ = balance(self.author)
            response = self.reader.call("POST", f"/authors/{self.author_id}/donations", {"amountCoins": 10, "message": "SRS"})
            reader_after, _ = balance(self.reader)
            author_after, _ = balance(self.author)
            return response.status in (200, 201) and reader_after == reader_before - 10 and author_after > author_before, {
                "donate": response.brief(), "reader": [reader_before, reader_after], "author": [author_before, author_after]}
        self.record("TC-PAY-07", "Ủng hộ trừ Coin độc giả và cộng tác giả", donate_success)

        def donate_insufficient():
            poor, _ = self.new_reader("srs_poor2")
            response = poor.call("POST", f"/authors/{self.author_id}/donations", {"amountCoins": 50})
            return 400 <= response.status < 500, {"response": response.brief()}
        self.record("TC-PAY-08", "Ủng hộ khi không đủ Coin bị từ chối", donate_insufficient)

        def donate_invalid_amount():
            response = self.reader.call("POST", f"/authors/{self.author_id}/donations", {"amountCoins": 0})
            return response.status == 400, {"response": response.brief()}
        self.record("TC-PAY-09", "Ủng hộ số Coin không hợp lệ bị từ chối", donate_invalid_amount)

        def withdraw_below_minimum():
            response = self.author.call("POST", "/wallet/withdraw-requests", {"amountCoins": 50, "bankAccountLabel": "SRS Bank"})
            return response.status == 400, {"response": response.brief()}
        self.record("TC-PAY-11", "Rút dưới hạn mức tối thiểu bị từ chối", withdraw_below_minimum)

        def withdraw_lock_and_reject():
            if balance(self.author)[0] < 100:
                deposit(self.author)
            before = balance(self.author)
            request = self.author.call("POST", "/wallet/withdraw-requests", {"amountCoins": 100, "bankAccountLabel": "SRS Bank"})
            locked = balance(self.author)
            request_id = (request.data or {}).get("withdrawRequestId")
            self.withdraw_reject_reason = f"Từ chối rút SRS {uuid.uuid4().hex[:6]}"
            reject = self.admin.call("POST", f"/admin/withdraw-requests/{request_id}/reject", {"reason": self.withdraw_reject_reason})
            after = balance(self.author)
            ok = request.status in (200, 201) and locked == (before[0] - 100, before[1] + 100) and reject.status == 200 and after == before
            return ok, {"before": before, "after_request": locked, "after_reject": after, "reject": reject.brief()}
        self.record("TC-PAY-12", "Yêu cầu rút đóng băng Coin; Admin từ chối thì trả lại", withdraw_lock_and_reject)

        def withdraw_reject_notified():
            reason = getattr(self, "withdraw_reject_reason", None)
            notified = self.wait(lambda: [item for item in (self.author.call("GET", "/notifications").data or []) if reason and reason in json.dumps(item, ensure_ascii=False)], timeout=20)
            return bool(notified), {"author_notified_with_reason": bool(notified)}
        self.record("TC-PAY-13", "Tác giả nhận thông báo từ chối rút kèm lý do", withdraw_reject_notified)

        def withdraw_approve():
            if balance(self.author)[0] < 100:
                deposit(self.author)
            before = balance(self.author)
            request = self.author.call("POST", "/wallet/withdraw-requests", {"amountCoins": 100, "bankAccountLabel": "SRS Bank"})
            request_id = (request.data or {}).get("withdrawRequestId")
            approve = self.admin.call("POST", f"/admin/withdraw-requests/{request_id}/approve", {})
            after = balance(self.author)
            tx = self.author.call("GET", "/wallet/transactions", params={"type": "WITHDRAW", "status": "SUCCESS"})
            ok = approve.status == 200 and after == (before[0] - 100, before[1]) and bool(tx.data)
            return ok, {"before": before, "after": after, "approve": approve.brief()}
        self.record("TC-PAY-14", "Admin duyệt rút thì trừ hẳn Coin đóng băng, giao dịch SUCCESS", withdraw_approve)

        def payment_rate_limit():
            statuses = [self.reader.call("POST", "/wallet/deposit-sessions", {"packageCode": "COIN_100"}).status for _ in range(40)]
            return 429 in statuses, {"requests": len(statuses), "status_counts": {str(s): statuses.count(s) for s in set(statuses)}}
        self.record("TC-PAY-15", "API thanh toán có giới hạn tần suất (429)", payment_rate_limit)

    # ADMIN NOVEL MANAGEMENT ----------------------------------------------------
    def admin_cases(self) -> None:
        # TC-ADM-01/02/04 use the DRAFT novel; removal and restore (TC-ADM-03/06/08) use the published pipeline
        # novel so the readback shows a public novel and chapter going away for guests and the author, then back.
        target = (getattr(self, "test_novel", {}) or {}).get("novelId")
        removed = getattr(self, "pipeline_novel", None)
        public_chapter = getattr(self, "clean_chapter_id", None)
        # An autosave creates the Mongo draft that the removal must archive (TC-ADM-08).
        chapter = self.sql("SELECT chapter_id FROM chapters WHERE novel_id = %s AND deleted_at IS NULL ORDER BY created_at LIMIT 1", (removed,))
        self.autosave = None
        if chapter:
            current = self.author.call("GET", f"/chapters/{chapter[0][0]}").data or {}
            version = (current.get("draft") or {}).get("version") or current.get("draftVersion") or 0
            self.autosave = self.author.call("PATCH", f"/chapters/{chapter[0][0]}", {
                "content": "Bản nháp autosave cho kiểm thử SRS.", "autosave": True, "expectedVersion": int(version)})

        def readback() -> Dict[str, Any]:
            listed = self.guest.call("GET", "/novels", params={"q": getattr(self, "pipeline_title", ""), "limit": 20}).data or []
            return {
                "guest_novel_detail": self.guest.call("GET", f"/reading/novels/{removed}").status,
                "guest_chapter": self.guest.call("GET", f"/reading/chapters/{public_chapter}").status,
                "guest_listing_has_novel": any(item.get("novelId") == removed for item in listed),
                "author_ide_chapter": self.author.call("GET", f"/chapters/{public_chapter}").status,
            }
        self.removal_before = readback()
        self.drafts_live_before = self.mongo()["draft_chapters"].count_documents({"novelId": removed, "deletedAt": None})

        def list_and_detail():
            listing = self.admin.call("GET", "/admin/novels", params={"q": "SRS Novel"})
            detail = self.admin.call("GET", f"/admin/novels/{target}")
            found = any(item.get("novelId") == target for item in listing.data or [])
            return listing.status == 200 and found and detail.status == 200, {"list": listing.brief(), "found": found, "detail": detail.brief()}
        self.record("TC-ADM-01", "Admin xem danh sách và chi tiết truyện", list_and_detail)

        def remove_requires_confirm():
            response = self.admin.call("DELETE", f"/admin/novels/{target}", {"reason": "SRS"})
            still = self.sql("SELECT deleted_at FROM novels WHERE novel_id = %s", (target,))[0][0]
            return response.status == 400 and still is None, {"response": response.brief(), "deleted_at": still}
        self.record("TC-ADM-02", "Gỡ truyện thiếu xác nhận không thay đổi dữ liệu", remove_requires_confirm)

        def non_admin_remove():
            response = self.author.call("DELETE", f"/admin/novels/{target}", {"confirm": True})
            return response.status == 403 and response.code == "AUTH_008", {"response": response.brief()}
        self.record("TC-ADM-04", "Người không phải Admin không gỡ được truyện (AUTH_008)", non_admin_remove)

        def remove_soft_and_notify():
            before = self.removal_before
            visible_before = before["guest_novel_detail"] == 200 and before["guest_chapter"] == 200 and before["guest_listing_has_novel"] and before["author_ide_chapter"] == 200
            reason = f"Gỡ truyện SRS {uuid.uuid4().hex[:6]}"
            response = self.admin.call("DELETE", f"/admin/novels/{removed}", {"confirm": True, "reason": reason})
            novel_deleted = self.sql("SELECT deleted_at IS NOT NULL FROM novels WHERE novel_id = %s", (removed,))[0][0]
            live_chapters = self.sql("SELECT count(*) FROM chapters WHERE novel_id = %s AND deleted_at IS NULL", (removed,))[0][0]
            listing = self.admin.call("GET", "/admin/novels", params={"q": getattr(self, "pipeline_title", "")})
            gone = all(item.get("novelId") != removed for item in listing.data or [])
            after = readback()
            hidden_after = after["guest_novel_detail"] == 404 and after["guest_chapter"] == 404 and not after["guest_listing_has_novel"] and after["author_ide_chapter"] == 404
            notified = self.wait(lambda: [item for item in (self.author.call("GET", "/notifications").data or [])
                                          if removed in json.dumps(item, default=str) and reason in json.dumps(item, ensure_ascii=False)], timeout=20) or []
            srs_wording = any("bị gỡ bởi admin" in json.dumps(item, ensure_ascii=False).lower() for item in notified)
            ok = (response.status in (200, 204) and visible_before and novel_deleted and live_chapters == 0 and gone and hidden_after
                  and bool(notified) and srs_wording)
            return ok, {"remove": response.brief(), "readback_before": before, "readback_after": after, "novel_soft_deleted": novel_deleted,
                        "live_chapters": live_chapters, "gone_from_admin_list": gone, "author_notified": bool(notified),
                        "srs_wording_present": srs_wording, "notification_title": notified[0].get("title") if notified else None}
        self.record("TC-ADM-03", "Gỡ mềm truyện đang công khai: khách và tác giả không còn đọc được truyện/chương, tác giả được báo", remove_soft_and_notify)

        def drafts_archived():
            db = self.mongo()
            drafts = db["draft_chapters"]
            total = drafts.count_documents({"novelId": removed})
            live = drafts.count_documents({"novelId": removed, "deletedAt": None})
            return total > 0 and live == 0, {"autosave": self.autosave.brief() if self.autosave else None, "drafts_total": total, "drafts_not_deleted": live,
                                             "mongo_db": db.name}
        self.record("TC-ADM-08", "Bản nháp Mongo của truyện bị gỡ được đánh dấu xoá", drafts_archived)

        def remove_missing():
            response = self.admin.call("DELETE", f"/admin/novels/{uuid.uuid4()}", {"confirm": True, "reason": "SRS acceptance"})
            return response.status == 404 and response.code == "CONTENT_001", {"response": response.brief()}
        self.record("TC-ADM-05", "Gỡ truyện không tồn tại trả CONTENT_001", remove_missing)

        def restore():
            # A different admin than the one who removed the novel (main forbids reversing one's own sanction).
            response = self.second_admin().call("POST", f"/admin/novels/{removed}/restore", {"reason": "SRS acceptance"})
            restored = self.sql("SELECT deleted_at IS NULL FROM novels WHERE novel_id = %s", (removed,))[0][0]
            expected = self.drafts_live_before
            live_drafts = self.wait(lambda: (lambda n: n if n == expected else None)(
                self.mongo()["draft_chapters"].count_documents({"novelId": removed, "deletedAt": None})), timeout=10)
            live_drafts = live_drafts if live_drafts is not None else self.mongo()["draft_chapters"].count_documents({"novelId": removed, "deletedAt": None})
            after = readback()
            ok = response.status in (200, 204) and restored and after == self.removal_before and live_drafts == expected
            return ok, {"restore": response.brief(), "visible_again": restored, "readback_after_restore": after,
                        "live_drafts_after_restore": live_drafts, "live_drafts_before_removal": expected}
        self.record("TC-ADM-06", "Admin khôi phục truyện đã gỡ: truyện, chương và bản nháp trở lại như trước", restore)
    # AI + PERMISSIONS ----------------------------------------------------------
    def ai_and_permission_cases(self) -> None:
        def copilot_suggestion():
            # TC-AI-04 with a working (fake) OpenAI-compatible model: the suggestion comes back, the model receives the
            # story context (characters of the novel, recent text, the author's instruction), and nothing is written to
            # the chapter until the author accepts it. A reader is refused.
            self.llm.mode, self.llm.requests = "ok", []
            chapter_before = self.author.call("GET", f"/chapters/{self.free_chapter_id}").data or {}
            instruction = "Viết tiếp đoạn Kael gặp Elara ở cổng thành"
            response = self.author.call("POST", "/ai/copilot/suggestions", {"novelId": self.novel_id, "chapterId": self.free_chapter_id,
                                                                            "instruction": instruction, "recentText": "Kael bước qua tàn tro."})
            sent = self.llm.requests[-1] if self.llm.requests else {}
            prompt = json.dumps(sent.get("messages", []), ensure_ascii=False)
            characters = [row[0] for row in self.sql("SELECT name FROM character_profiles WHERE novel_id = %s AND deleted_at IS NULL", (self.novel_id,))]
            chapter_after = self.author.call("GET", f"/chapters/{self.free_chapter_id}").data or {}
            same_chapter = (chapter_before.get("content"), chapter_before.get("draftVersion"), (chapter_before.get("draft") or {}).get("version")) == \
                           (chapter_after.get("content"), chapter_after.get("draftVersion"), (chapter_after.get("draft") or {}).get("version"))
            reader = self.reader.call("POST", "/ai/copilot/suggestions", {"novelId": self.novel_id, "instruction": instruction})
            data = response.data or {}
            ok = (response.status == 200 and data.get("suggestion") == STUB_SUGGESTION and instruction in prompt
                  and bool(characters) and any(name in prompt for name in characters) and "Kael bước qua tàn tro." in prompt
                  and same_chapter and reader.status == 403)
            return ok, {"suggest": response.brief(), "suggestion_matches_model": data.get("suggestion") == STUB_SUGGESTION,
                        "model_requests": len(self.llm.requests), "instruction_in_prompt": instruction in prompt,
                        "story_characters_in_prompt": [n for n in characters if n in prompt][:5], "chapter_unchanged": same_chapter,
                        "reader": reader.brief()}
        self.record("TC-AI-04", "Writing Copilot (mô hình giả): gợi ý theo ngữ cảnh truyện, không tự ghi vào chương; độc giả bị chặn", copilot_suggestion)

        def ai_fallback():
            # The API points at StubLlmProvider: a provider that answers 503, then one that hangs past the
            # timeout, then a closed port. Each must give AI_001 within 5 s, and the author must still save.
            expected = {"error": "provider_http_503", "hang": "timeout", "down": "unreachable"}
            outcomes, ok = {}, True
            for mode, reason in expected.items():
                if mode == "down":
                    self.llm.stop()
                else:
                    self.llm.mode = mode
                response = self.author.call("POST", "/ai/copilot/suggestions", {"novelId": self.novel_id, "instruction": "Viết tiếp đoạn mở đầu"})
                error = response.json.get("error") if isinstance(response.json, dict) else None
                details = error.get("details") if isinstance(error, dict) else None
                got = details.get("reason") if isinstance(details, dict) else None
                outcomes[mode] = {"response": response.brief(), "reason": got}
                ok = ok and response.status == 503 and response.code == "AI_001" and got == reason and response.elapsed_ms < 5000
            current = self.author.call("GET", f"/chapters/{self.free_chapter_id}").data or {}
            version = (current.get("draft") or {}).get("version") or current.get("draftVersion") or 0
            save = self.author.call("PATCH", f"/chapters/{self.free_chapter_id}", {
                "content": "Tác giả viết tay tiếp sau khi AI lỗi (SRS TC-AI-06).", "autosave": True, "expectedVersion": int(version)})
            ok = ok and save.status == 200
            return ok, {"provider": outcomes, "api_timeout_ms": AI_TIMEOUT_MS, "manual_save_after_ai_failure": save.brief()}
        self.record("TC-AI-06", "AI không sẵn sàng (provider 503, treo, mất kết nối) trả AI_001 trong 5 giây, không chặn thao tác", ai_fallback)

        def permission_matrix():
            checks = {
                "guest_reads_free_chapter": self.guest.call("GET", f"/reading/chapters/{self.free_chapter_id}").status == 200,
                "guest_cannot_follow": self.guest.call("POST", f"/authors/{self.author_id}/follow").status == 401,
                "author_cannot_admin": self.author.call("GET", "/admin/users").status == 403,
                "reader_cannot_moderate": self.reader.call("GET", "/admin/moderation/reviews").status == 403,
            }
            return all(checks.values()), checks
        self.record("TC-SYS-01", "Ma trận quyền Guest/Reader/Author/Admin", permission_matrix)

        def novel_list_latency():
            samples = [self.guest.call("GET", "/novels", params={"limit": 20}).elapsed_ms for _ in range(5)]
            return max(samples) < 2000, {"samples_ms": samples}
        self.record("TC-SYS-03", "Danh sách truyện phản hồi dưới 2 giây (local)", novel_list_latency)

        # TC-SYS-05 checks the production deployment configuration in the repo: HTTPS on the web server and
        # scheduled backups of both databases (docker-compose.prod.yml). Running them for real is
        # scripts/verify_deploy_https_backup.py. Uptime 99.9% cannot be measured locally, so it is reported, not asserted.
        def deployment_config():
            def read(*parts: str) -> str:
                path = os.path.join(REPO_ROOT, *parts)
                return open(path, encoding="utf-8").read() if os.path.exists(path) else ""
            nginx = read("web", "nginx.https.conf")
            prod = read("docker-compose.prod.yml")
            pg_script = read("deploy", "backup", "backup-postgres.sh")
            mongo_script = read("deploy", "backup", "backup-mongo.sh")
            checks = {
                "https_listen_443_ssl": bool(re.search(r"listen\s+443\s+ssl", nginx)),
                "https_certificate": "ssl_certificate " in nginx and "ssl_certificate_key " in nginx,
                "http_redirects_to_https": "return 301 https://" in nginx,
                "hsts": "Strict-Transport-Security" in nginx,
                "prod_compose_uses_https_conf": "web/nginx.https.conf:/etc/nginx/conf.d/default.conf" in prod,
                "postgres_backup_service": "postgres-backup:" in prod and "backup-postgres.sh" in prod
                                           and "pg_dump" in pg_script,
                "mongo_backup_service": "mongo-backup:" in prod and "backup-mongo.sh" in prod
                                        and "mongodump" in mongo_script,
                "backup_retention": "BACKUP_KEEP_DAYS" in pg_script and "BACKUP_KEEP_DAYS" in mongo_script,
            }
            return all(checks.values()), {
                **checks,
                "nginx_listen": re.findall(r"listen\s+([^;]+);", nginx),
                "dev_nginx_listen": re.findall(r"listen\s+([^;]+);", read("web", "nginx.conf")),
                "uptime": "không đo được ở local",
                "files": ["web/nginx.https.conf", "docker-compose.prod.yml", "deploy/backup/backup-postgres.sh",
                          "deploy/backup/backup-mongo.sh"],
            }
        self.record("TC-SYS-05", "Cấu hình HTTPS và sao lưu cơ sở dữ liệu trong repo", deployment_config)

    # EXTENDED -----------------------------------------------------------------
    # Chức năng có code nhưng chưa có test case trong danh mục 09/11 (docs/testing/srs-test-cases.md mục 11),
    # cùng các mục trước đây ghi NOT_IMPLEMENTED/NOT_RUN/MANUAL mà nay đã chạy được (TC-SOC-08, TC-SOC-14, TC-NOV-11).
    def mail_code(self, email: str) -> Optional[str]:
        inbox = os.environ.get("EPHURIN_E2E_MAILPIT_URL", "http://localhost:8026").rstrip("/")

        def latest_code():
            search = httpx.get(f"{inbox}/api/v1/search", params={"query": f"to:{email}"}, timeout=5)
            search.raise_for_status()
            for item in search.json().get("messages", []):
                if item["Subject"] == "Xác nhận tài khoản StoryCraft":
                    message = httpx.get(f"{inbox}/api/v1/message/{item['ID']}", timeout=5)
                    message.raise_for_status()
                    match = re.search(r"Mã dự phòng là (\d{8})", message.json().get("Text", ""))
                    if match:
                        return match.group(1)
            return None
        return self.wait(latest_code, timeout=10, step=0.25)

    def second_author(self) -> Tuple[Client, Dict[str, str]]:
        """A fresh account made AUTHOR inside the disposable database (fixture), then logged in again."""
        if getattr(self, "_second_author", None):
            return self._second_author
        _, account = self.new_reader("srs_author2")
        self.sql("UPDATE users SET role = 'AUTHOR' WHERE email = %s", (account["email"],))
        client = Client(self.stack.api_url)
        assert client.login(account["email"], account["password"]).status == 200
        self._second_author = (client, account)
        return self._second_author

    def second_admin(self) -> Client:
        """A second SUPER_ADMIN (fixture in the disposable database). Main forbids an admin from reversing their own
        sanction (SANCTION_SELF_REVERSE, sanction-guard.ts), so restores and appeal decisions need another admin."""
        if getattr(self, "_second_admin", None):
            return self._second_admin
        _, account = self.new_reader("srs_admin2")
        user_id = str(self.sql("SELECT user_id FROM users WHERE email = %s", (account["email"],))[0][0])
        self.sql("UPDATE users SET role = 'ADMIN' WHERE user_id = %s", (user_id,))
        self.sql("INSERT INTO admin_access (user_id, scope) VALUES (%s, 'SUPER_ADMIN') ON CONFLICT (user_id) DO UPDATE SET scope = 'SUPER_ADMIN'", (user_id,))
        client = Client(self.stack.api_url)
        assert client.login(account["email"], account["password"]).status == 200
        self._second_admin = client
        return client

    def publish_novel(self, author: Client, title: str, chapters: int = 2) -> Tuple[Optional[str], Dict[str, Any]]:
        """Creates a novel with valid chapters, submits it, records what a guest sees, then lets the admin approve."""
        synopsis = "Tóm tắt kiểm thử SRS mở rộng. " * 10
        long_text = "Nội dung chương đủ dài dùng cho kiểm thử theo SRS. " * 15
        created = author.call("POST", "/novels", {"title": title, "synopsis": synopsis, "genre": "Fantasy", "tags": []})
        novel_id = (created.data or {}).get("novelId")
        for index in range(1, chapters + 1):
            author.call("POST", f"/novels/{novel_id}/chapters", {"title": f"Chương {index}", "content": long_text})
        submit = author.call("POST", f"/novels/{novel_id}/submit-publish")
        status_of = lambda: (self.sql("SELECT status FROM novels WHERE novel_id = %s", (novel_id,)) or [[None]])[0][0]
        pending = self.wait(lambda: (lambda s: s if s in ("PENDING_MODERATION", "PUBLISHED", "REJECTED") else None)(status_of()), timeout=20) or status_of()
        guest_before = self.guest.call("GET", f"/reading/novels/{novel_id}").status
        approved = None
        if pending == "PENDING_MODERATION":
            review = self.sql("SELECT review_id FROM moderation_reviews WHERE target_id = %s AND status = 'PENDING' ORDER BY created_at DESC LIMIT 1", (novel_id,))
            if review:
                approved = self.admin.call("POST", f"/admin/moderation/reviews/{review[0][0]}/resolve", {"decision": "APPROVED", "reason": "SRS acceptance"})
        final = self.wait(lambda: (lambda s: s if s == "PUBLISHED" else None)(status_of()), timeout=20) or status_of()
        return novel_id, {"submit": submit.brief(), "status_after_submit": pending, "guest_before_approval": guest_before,
                          "admin_approval": approved.brief() if approved else None, "final_status": final,
                          "guest_after_approval": self.guest.call("GET", f"/reading/novels/{novel_id}").status}

    def publish_chapter(self, author: Client, novel_id: str, title: str) -> Tuple[Optional[str], Optional[str]]:
        long_text = "Nội dung chương đủ dài dùng cho kiểm thử theo SRS. " * 15
        created = author.call("POST", f"/novels/{novel_id}/chapters", {"title": title, "content": long_text})
        chapter_id = (created.data or {}).get("chapterId")
        author.call("POST", f"/chapters/{chapter_id}/submit-publish")
        status_of = lambda: (self.sql("SELECT status FROM chapters WHERE chapter_id = %s", (chapter_id,)) or [[None]])[0][0]
        status = self.wait(lambda: (lambda s: s if s in ("PENDING_MODERATION", "PUBLISHED", "REJECTED") else None)(status_of()), timeout=20) or status_of()
        if status == "PENDING_MODERATION":
            review = self.sql("SELECT review_id FROM moderation_reviews WHERE target_id = %s AND status = 'PENDING' ORDER BY created_at DESC LIMIT 1", (chapter_id,))
            if review:
                self.admin.call("POST", f"/admin/moderation/reviews/{review[0][0]}/resolve", {"decision": "APPROVED", "reason": "SRS acceptance"})
            status = self.wait(lambda: (lambda s: s if s == "PUBLISHED" else None)(status_of()), timeout=20) or status_of()
        return chapter_id, status

    def extended_cases(self) -> None:
        # AUTH: email verification ----------------------------------------------
        def wrong_code_rejected():
            suffix = uuid.uuid4().hex[:8]
            account = {"email": f"srs_code_{suffix}@gmail.com", "username": f"srs_code_{suffix}", "password": STRONG_PASSWORD}
            client = Client(self.stack.api_url)
            pending = client.call("POST", "/auth/register", account, auth=False)
            registration_id = (pending.data or {}).get("registrationId")
            real = self.mail_code(account["email"])
            wrong = "00000000" if real != "00000000" else "11111111"
            verify = client.call("POST", "/auth/register/verify", {"registrationId": registration_id, "code": wrong}, auth=False)
            login = Client(self.stack.api_url).call("POST", "/auth/login", {"identifier": account["email"], "password": account["password"]}, auth=False)
            users = self.sql("SELECT count(*) FROM users WHERE email = %s", (account["email"],))[0][0]
            ok = pending.status == 202 and bool(real) and 400 <= verify.status < 500 and login.status == 401 and users == 0
            return ok, {"register": pending.brief(), "mail_code_received": bool(real), "verify_wrong_code": verify.brief(),
                        "login_before_verify": login.brief(), "users_created": users}
        self.record("TC-AUTH-14", "Đăng ký chưa xác nhận email: mã sai bị từ chối, chưa tạo tài khoản, chưa đăng nhập được", wrong_code_rejected)

        def cancelled_registration():
            suffix = uuid.uuid4().hex[:8]
            account = {"email": f"srs_cancel_{suffix}@gmail.com", "username": f"srs_cancel_{suffix}", "password": STRONG_PASSWORD}
            client = Client(self.stack.api_url)
            pending = client.call("POST", "/auth/register", account, auth=False)
            registration_id = (pending.data or {}).get("registrationId")
            code = self.mail_code(account["email"])
            # Cancelling is bound to the browser that began the signup: the web Origin plus the registration cookie.
            origin = {"Origin": self.stack.web_url.rstrip("/")}
            foreign = Client(self.stack.api_url).call("POST", "/auth/register/cancel", {"registrationId": registration_id}, auth=False, headers=origin)
            cancel = client.call("POST", "/auth/register/cancel", {"registrationId": registration_id}, auth=False, headers=origin)
            verify = client.call("POST", "/auth/register/verify", {"registrationId": registration_id, "code": code or "00000000"}, auth=False)
            users = self.sql("SELECT count(*) FROM users WHERE email = %s", (account["email"],))[0][0]
            ok = (pending.status == 202 and bool(code) and foreign.status == 403 and cancel.status in (200, 204)
                  and 400 <= verify.status < 500 and users == 0)
            return ok, {"register": pending.brief(), "cancel_from_other_client": foreign.brief(), "cancel": cancel.brief(),
                        "verify_after_cancel": verify.brief(), "users_created": users}
        self.record("TC-AUTH-15", "Huỷ phiên đăng ký (chỉ từ trình duyệt đã đăng ký) thì mã xác nhận cũ không còn dùng được", cancelled_registration)

        # NOVEL: final admin approval, story bible ownership -----------------------
        def first_publish_waits_for_admin():
            novel_id, detail = self.publish_novel(self.author, f"SRS Approval {uuid.uuid4().hex[:6]}")
            self.approval_novel = novel_id
            ok = (detail["status_after_submit"] == "PENDING_MODERATION" and detail["guest_before_approval"] == 404
                  and detail["admin_approval"] is not None and detail["final_status"] == "PUBLISHED" and detail["guest_after_approval"] == 200)
            return ok, detail
        self.record("TC-NOV-15", "Xuất bản lần đầu chờ Admin duyệt: khách chưa thấy truyện cho tới khi được duyệt", first_publish_waits_for_admin)

        def story_bible_ownership():
            other, _ = self.second_author()
            own = self.author.call("POST", f"/novels/{self.novel_id}/characters",
                                   {"name": f"Nhân vật SRS {uuid.uuid4().hex[:4]}", "role": "SUPPORTING", "description": "Nhân vật kiểm thử"})
            listed = self.author.call("GET", f"/novels/{self.novel_id}/characters")
            event = self.author.call("POST", f"/novels/{self.novel_id}/timeline-events", {"title": "Sự kiện SRS", "eventOrder": 1, "summary": "Mốc thời gian kiểm thử"})
            character_id = (own.data or {}).get("characterId") or (own.data or {}).get("id")
            names = [item.get("name") for item in listed.data or []]
            source = (own.data or {}).get("source")
            foreign_list = other.call("GET", f"/novels/{self.novel_id}/characters")
            foreign_edit = other.call("PATCH", f"/characters/{character_id}", {"name": "Bị sửa trái phép"}) if character_id else None
            reader_list = self.reader.call("GET", f"/novels/{self.novel_id}/characters")
            ok = (own.status in (200, 201) and source == "AUTHOR_MANUAL" and (own.data or {}).get("name") in names and event.status in (200, 201)
                  and foreign_list.status == 403 and foreign_edit is not None and foreign_edit.status in (403, 404) and reader_list.status == 403)
            return ok, {"create_character": own.brief(), "source": source, "listed": len(names), "create_timeline": event.brief(),
                        "other_author_list": foreign_list.brief(), "other_author_edit": foreign_edit.brief() if foreign_edit else None,
                        "reader_list": reader_list.brief()}
        self.record("TC-NOV-11", "Nhân vật/timeline lưu kèm nguồn; tác giả khác và độc giả bị chặn", story_bible_ownership)

        # READING: line bookmarks ---------------------------------------------------
        def entry_id(item: Dict[str, Any]) -> Optional[str]:
            return item.get("bookmarkId") or item.get("id")

        def line_bookmark():
            body = {"novelId": self.novel_id, "chapterId": self.free_chapter_id, "paragraphIndex": 2, "pageOffset": 0.25,
                    "excerpt": "Đoạn trích kiểm thử", "startOffset": 10, "endOffset": 42}
            created = self.reader.call("POST", "/reading/bookmark-entries/me", body)
            bookmark_id = entry_id(created.data or {})
            listed = self.reader.call("GET", "/reading/bookmark-entries/me", params={"novelId": self.novel_id})
            found = any(entry_id(item) == bookmark_id for item in listed.data or [])
            other = self.reader_b.call("GET", "/reading/bookmark-entries/me", params={"novelId": self.novel_id})
            leaked = any(entry_id(item) == bookmark_id for item in other.data or [])
            invalid = self.reader.call("POST", "/reading/bookmark-entries/me", {**body, "startOffset": 50, "endOffset": 40})
            removed = self.reader.call("DELETE", f"/reading/bookmark-entries/me/{bookmark_id}") if bookmark_id else None
            after = self.reader.call("GET", "/reading/bookmark-entries/me", params={"novelId": self.novel_id})
            gone = all(entry_id(item) != bookmark_id for item in after.data or [])
            ok = created.status == 201 and found and not leaked and invalid.status == 400 and removed is not None and removed.status == 204 and gone
            return ok, {"create": created.brief(), "listed": found, "visible_to_other_reader": leaked, "end_before_start": invalid.brief(),
                        "delete": removed.brief() if removed else None, "gone_after_delete": gone}
        self.record("TC-READ-15", "Đánh dấu theo dòng: lưu vị trí và đoạn trích, chỉ chủ sở hữu thấy, vị trí sai bị từ chối, xoá được", line_bookmark)

        # SOCIAL: paragraph comments, replies, ratings, novel bell, forum -----------
        def paragraph_comment():
            text = f"Bình luận theo đoạn SRS {uuid.uuid4().hex[:6]}"
            created = self.reader.call("POST", f"/chapters/{self.free_chapter_id}/comments", {"content": text, "paragraphOffset": 3})
            same = self.guest.call("GET", f"/chapters/{self.free_chapter_id}/comments", params={"paragraphOffset": 3, "limit": 100})
            other = self.guest.call("GET", f"/chapters/{self.free_chapter_id}/comments", params={"paragraphOffset": 7, "limit": 100})
            in_same = [item for item in same.data or [] if item.get("content") == text]
            in_other = any(item.get("content") == text for item in other.data or [])
            self.paragraph_comment_id = (created.data or {}).get("commentId")
            ok = created.status == 201 and bool(in_same) and in_same[0].get("paragraphOffset") == 3 and not in_other
            return ok, {"create": created.brief(), "listed_at_paragraph_3": bool(in_same), "listed_at_paragraph_7": in_other,
                        "paragraph_offset": in_same[0].get("paragraphOffset") if in_same else None}
        self.record("TC-SOC-08", "Bình luận theo đoạn: lưu ParagraphOffset và chỉ hiện ở đúng đoạn", paragraph_comment)

        def reply_and_reaction():
            parent = getattr(self, "paragraph_comment_id", None)
            if not parent:
                return False, {"error": "no comment from TC-SOC-08"}
            text = f"Trả lời SRS {uuid.uuid4().hex[:6]}"
            reply = self.reader_b.call("POST", f"/comments/{parent}/replies", {"content": text})
            replies = self.guest.call("GET", f"/comments/{parent}/replies")
            listed = any(item.get("content") == text for item in replies.data or [])
            like = self.reader_b.call("PUT", f"/comments/{parent}/reaction", {"reaction": "LIKE"})
            guest_like = self.guest.call("PUT", f"/comments/{parent}/reaction", {"reaction": "LIKE"})
            ok = reply.status == 201 and listed and like.status == 200 and guest_like.status == 401
            return ok, {"reply": reply.brief(), "reply_listed": listed, "like": like.brief(), "guest_like": guest_like.brief()}
        self.record("TC-SOC-15", "Trả lời bình luận và bày tỏ cảm xúc; khách không bày tỏ được", reply_and_reaction)

        def novel_rating():
            review_text = f"Đánh giá SRS {uuid.uuid4().hex[:6]}"
            rated = self.reader_b.call("PUT", f"/novels/{self.novel_id}/rating", {"score": 8, "review": review_text})
            reviews = self.guest.call("GET", f"/novels/{self.novel_id}/reviews", params={"limit": 50})
            listed = any(review_text in json.dumps(item, ensure_ascii=False) for item in reviews.data or [])
            out_of_range = self.reader_b.call("PUT", f"/novels/{self.novel_id}/rating", {"score": 11})
            by_author = self.author.call("PUT", f"/novels/{self.novel_id}/rating", {"score": 10})
            guest = self.guest.call("PUT", f"/novels/{self.novel_id}/rating", {"score": 5})
            removed = self.reader_b.call("DELETE", f"/novels/{self.novel_id}/rating")
            ok = (rated.status == 200 and (rated.data or {}).get("myRating") == 8 and listed and out_of_range.status == 400
                  and by_author.status == 403 and guest.status == 401 and removed.status == 200 and (removed.data or {}).get("myRating") is None)
            return ok, {"rate": rated.brief(), "my_rating": (rated.data or {}).get("myRating"), "review_listed": listed,
                        "score_11": out_of_range.brief(), "author_rates": by_author.brief(), "guest_rates": guest.brief(), "remove": removed.brief()}
        self.record("TC-SOC-16", "Đánh giá truyện 1–10 kèm nhận xét; ngoài khoảng, tác giả và khách bị từ chối; xoá được", novel_rating)

        def novel_bell():
            target = getattr(self, "approval_novel", None)
            if not target:
                return False, {"error": "no published novel from TC-NOV-15"}
            follow = self.reader_b.call("PUT", f"/novels/{target}/follow")
            bell = self.reader_b.call("PUT", f"/novels/{target}/notifications", {"enabled": True})
            chapter_id, status = self.publish_chapter(self.author, target, "Chương có chuông")
            notified = self.wait(lambda: [item for item in (self.reader_b.call("GET", "/notifications").data or [])
                                          if chapter_id and chapter_id in json.dumps(item, default=str)], timeout=25) or []
            reader_b_id = self.reader_b.user.get("userId") or self.reader_b.user.get("id")
            rows = self.sql("SELECT count(*) FROM notification_events WHERE user_id = %s AND payload::text LIKE %s",
                            (reader_b_id, f"%{chapter_id}%"))[0][0] if chapter_id and reader_b_id else -1
            ok = (follow.status == 200 and bell.status == 200 and (bell.data or {}).get("notificationsEnabled") is True
                  and status == "PUBLISHED" and len(notified) == 1 and rows == 1)
            return ok, {"follow": follow.brief(), "bell": bell.brief(), "chapter_status": status, "notifications_for_chapter": len(notified), "events": rows}
        self.record("TC-SOC-17", "Bật chuông thông báo truyện: chương mới tạo đúng một thông báo cho độc giả", novel_bell)

        def no_followers_no_notification():
            author, _ = self.second_author()
            novel_id, detail = self.publish_novel(author, f"SRS Lonely {uuid.uuid4().hex[:6]}")
            chapter_id, status = self.publish_chapter(author, novel_id, "Chương không ai theo dõi") if novel_id else (None, None)
            time.sleep(2)
            rows = self.sql("SELECT count(*) FROM notification_events WHERE type = 'NEW_CHAPTER' AND payload::text LIKE %s",
                            (f"%{chapter_id}%",))[0][0] if chapter_id else -1
            return status == "PUBLISHED" and rows == 0, {"novel": detail.get("final_status"), "chapter_status": status, "new_chapter_events": rows}
        self.record("TC-SOC-14", "Tác giả không có người theo dõi đăng chương: không tạo thông báo chương mới", no_followers_no_notification)

        def forum_topic():
            categories = self.guest.call("GET", "/discussions/categories")
            category = next(iter(categories.data or []), {}) if isinstance(categories.data, list) else {}
            category_id = category.get("categoryId") or category.get("id")
            title = f"Chủ đề SRS {uuid.uuid4().hex[:6]}"
            guest_post = self.guest.call("POST", "/discussions", {"title": title, "body": "Khách thử đăng chủ đề.", "categoryId": category_id})
            created = self.reader.call("POST", "/discussions", {"title": title, "body": "Nội dung chủ đề thảo luận kiểm thử theo SRS, đủ dài để hợp lệ.", "categoryId": category_id})
            topic_id = (created.data or {}).get("topicId") or (created.data or {}).get("id")
            detail = self.guest.call("GET", f"/discussions/{topic_id}") if topic_id else None
            comment = self.reader_b.call("POST", f"/discussions/{topic_id}/comments", {"body": "Bình luận diễn đàn kiểm thử."}) if topic_id else None
            like = self.reader_b.call("PUT", f"/discussions/{topic_id}/reaction") if topic_id else None
            foreign_edit = self.reader_b.call("PATCH", f"/discussions/{topic_id}", {"title": "Sửa trái phép"}) if topic_id else None
            ok = (categories.status == 200 and bool(category_id) and guest_post.status == 401 and created.status in (200, 201)
                  and detail is not None and detail.status == 200 and comment is not None and comment.status in (200, 201)
                  and like is not None and like.status == 200 and foreign_edit is not None and foreign_edit.status in (403, 404))
            return ok, {"categories": categories.brief(), "guest_post": guest_post.brief(), "create": created.brief(),
                        "guest_reads_topic": detail.brief() if detail else None, "comment": comment.brief() if comment else None,
                        "like": like.brief() if like else None, "other_reader_edit": foreign_edit.brief() if foreign_edit else None}
        self.record("TC-SOC-18", "Diễn đàn: độc giả tạo chủ đề, người khác bình luận và thích; khách chỉ xem; không sửa được chủ đề người khác", forum_topic)

        # ADMIN: account appeals ------------------------------------------------------
        def account_appeal():
            _, account = self.new_reader("srs_appeal")
            user_id = str(self.sql("SELECT user_id FROM users WHERE email = %s", (account["email"],))[0][0])
            lock = self.admin.call("PATCH", f"/admin/users/{user_id}/lock", {"reason": "Khoá để kiểm thử kháng nghị SRS"})
            login = Client(self.stack.api_url).call("POST", "/auth/login", {"identifier": account["email"], "password": account["password"]}, auth=False)
            appeal_client = Client(self.stack.api_url)
            session = appeal_client.call("POST", "/account/appeal-session", {"identifier": account["email"], "password": account["password"]}, auth=False)
            appeal_client.token = (session.data or {}).get("token")
            decisions = appeal_client.call("GET", "/account/decisions")
            audit_id = next((item.get("audit_id") for item in decisions.data or [] if item.get("action") == "LOCK"), None)
            short = appeal_client.call("POST", "/account/appeals", {"auditId": audit_id, "message": "ngắn"}) if audit_id else None
            appeal = appeal_client.call("POST", "/account/appeals", {"auditId": audit_id, "message": "Tôi xin kháng nghị quyết định khoá tài khoản này."}) if audit_id else None
            duplicate = appeal_client.call("POST", "/account/appeals", {"auditId": audit_id, "message": "Gửi lại kháng nghị lần thứ hai."}) if audit_id else None
            appeal_id = (appeal.data or {}).get("appeal_id") if appeal else None
            queue = self.admin.call("GET", "/admin/appeals", params={"status": "OPEN", "limit": 50})
            queued = any(item.get("appeal_id") == appeal_id for item in queue.data or []) if isinstance(queue.data, list) else False
            self_resolve = self.admin.call("POST", f"/admin/appeals/{appeal_id}/resolve", {"decision": "ACCEPTED", "reason": "Admin đã khoá tự xử"}) if appeal_id else None
            reader_queue = self.reader.call("GET", "/admin/appeals")
            other_resolve = self.second_admin().call("POST", f"/admin/appeals/{appeal_id}/resolve", {"decision": "ACCEPTED", "reason": "Chấp nhận kháng nghị SRS"}) if appeal_id else None
            relogin = Client(self.stack.api_url).call("POST", "/auth/login", {"identifier": account["email"], "password": account["password"]}, auth=False)
            ok = (lock.status == 200 and login.code == "AUTH_004" and session.status == 200 and bool(audit_id) and short is not None and short.status == 400
                  and appeal is not None and appeal.status == 201 and duplicate is not None and duplicate.status == 409 and queued
                  and self_resolve is not None and self_resolve.status == 403 and reader_queue.status == 403
                  and other_resolve is not None and other_resolve.status == 200 and relogin.status == 200)
            return ok, {"lock": lock.brief(), "login_locked": login.brief(), "appeal_session": session.brief(), "decision_found": bool(audit_id),
                        "short_message": short.brief() if short else None, "appeal": appeal.brief() if appeal else None,
                        "duplicate": duplicate.brief() if duplicate else None, "in_admin_queue": queued,
                        "same_admin_resolves": self_resolve.brief() if self_resolve else None, "reader_opens_queue": reader_queue.brief(),
                        "other_admin_accepts": other_resolve.brief() if other_resolve else None, "login_after_accept": relogin.brief()}
        self.record("TC-ADM-09", "Kháng nghị khoá tài khoản: gửi qua phiên kháng nghị, không gửi trùng; admin khác chấp nhận thì đăng nhập lại được", account_appeal)

    def run(self) -> None:
        self.setup()
        for group in (self.auth_cases, self.reading_cases, self.social_cases, self.moderation_cases,
                      self.novel_cases, self.wallet_cases, self.extended_cases, self.admin_cases, self.ai_and_permission_cases):
            print(f"\n[{group.__name__}]")
            try:
                group()
            except Exception as error:
                traceback.print_exc()
                self.results.append({"id": f"{group.__name__}-setup", "title": "group aborted", "result": "FAIL", "detail": str(error), "seconds": 0})


def git_info() -> Dict[str, Any]:
    git = os.environ.get("GIT_EXECUTABLE") or shutil.which("git") or "git"

    def run(args: str) -> str:
        return subprocess.run(f'"{git}" {args}', shell=True, capture_output=True, text=True, cwd=REPO_ROOT).stdout.strip()
    return {"head_sha": run("rev-parse HEAD"), "branch": run("rev-parse --abbrev-ref HEAD"),
            "working_tree_dirty": bool(run("status --porcelain --untracked-files=no"))}


def main() -> int:
    stack = IsolatedStack(config_from_env("srs", default_backend_port=4314, default_web_port=5314))
    try:
        stack.preflight()
    except RefusedError as error:
        print(f"REFUSED: {error}. Nothing was written.")
        return REFUSED_EXIT_CODE
    password = os.environ.get("EPHURIN_E2E_DEMO_PASSWORD")
    if not password:
        print("REFUSED: missing EPHURIN_E2E_DEMO_PASSWORD. Nothing was written.")
        return REFUSED_EXIT_CODE

    evidence_dir = os.environ.get("EPHURIN_E2E_EVIDENCE_DIR") or os.path.join(tempfile.gettempdir(), "ephurin-e2e", stack.config.db_name)
    os.makedirs(evidence_dir, exist_ok=True)
    info = git_info()
    print(f"SRS ACCEPTANCE  branch={info['branch']} head={info['head_sha']} db={stack.config.db_name} policy={POLICY_VERSION}")
    shared_before = fingerprint_shared()
    suite: Optional[Suite] = None
    failure = None
    llm = StubLlmProvider()
    # The stack passes this process's environment to the API (dotenv does not override it).
    os.environ["AI_LLM_BASE_URL"] = llm.base_url
    os.environ["AI_LLM_TIMEOUT_MS"] = str(AI_TIMEOUT_MS)
    os.environ["SMTP_URL"] = os.environ.get("EPHURIN_E2E_SMTP_URL", "smtp://localhost:1026")
    os.environ["SMTP_FROM"] = "StoryCraft <no-reply@storycraft.test>"
    try:
        stack.start()
        suite = Suite(stack, password, llm)
        suite.run()
    except Exception as error:
        failure = f"{type(error).__name__}: {error}"
        traceback.print_exc()
    finally:
        stack.stop()
        llm.stop()
    shared_after = fingerprint_shared()
    results = suite.results if suite else []
    failed = [r for r in results if r["result"] != "PASS"]
    evidence = {
        "gate": "SRS-ACCEPTANCE", "policy_version": POLICY_VERSION, "tested_code_sha": info["head_sha"], "branch": info["branch"],
        "working_tree_dirty": info["working_tree_dirty"], "disposable_database": stack.config.db_name,
        "stack_steps": stack.steps, "db_ownership": stack.ownership, "teardown_ok": stack.teardown_ok,
        "shared_fingerprint_before": shared_before["sha256"], "shared_fingerprint_after": shared_after["sha256"],
        "shared_changes": diff_fingerprints(shared_before, shared_after), "failure": failure,
        "checks_total": len(results), "checks_failed": len(failed), "results": results,
    }
    evidence["verdict"] = "PASS" if results and not failed and failure is None and stack.teardown_ok and not evidence["shared_changes"] else "FAIL"
    with open(os.path.join(evidence_dir, "srs-acceptance-evidence.json"), "w", encoding="utf-8") as handle:
        json.dump(evidence, handle, indent=2, ensure_ascii=False, default=str)
    print(f"\nChecks: {len(results) - len(failed)}/{len(results)} PASS; teardown_ok={stack.teardown_ok}; shared_changes={evidence['shared_changes'] or 'none'}")
    for record in failed:
        print(f"  FAIL {record['id']} {record['title']}: {json.dumps(record['detail'], ensure_ascii=False, default=str)[:200]}")
    print(f"VERDICT = {evidence['verdict']}  (evidence: {evidence_dir})")
    return 0 if evidence["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
