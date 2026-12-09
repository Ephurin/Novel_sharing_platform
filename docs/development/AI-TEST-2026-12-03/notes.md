### Môi trường chạy

- Git worktree tách rời tại origin/main `b460c2aae926aa6a7e3b8d1c7b6efde2c14b4269`, ở thư mục ngoài checkout dùng chung. Không đổi nhánh, không sửa gì trong checkout dùng chung.
- Cổng dùng: backend 4361–4399, web 5361–5399, ai-service 8361–8399. Không đụng 4000, 5173, 8000 (lúc chạy, 4000 và 5173 đang có dev server của session khác).
- MongoDB: `mongodb://[::1]:27017` (Docker). Trên máy có thêm một MongoDB 9.0 của Windows ở 127.0.0.1, nên phải chỉ rõ máy chủ.
- Python: `ephurin-test-venv`. Đã cài lại pytest 9.2.0, pytest-html, allure-pytest, selenium vào venv này ngày 2026-12-03, vì ứng dụng Claude ảo hoá AppData nên các lần cài trước chỉ có trong lớp ảo.

### Các lần thử bị huỷ do môi trường (bảng kết quả trong `_huy-moi-truong/`, không tính vào tỉ lệ đạt)

Trong repo chỉ giữ uns-*.csv và summary.json của các lần huỷ; log thô của chúng và thư mục llure-results của đợt 3 (tổng 505 tệp, 15 MB) được lưu ngoài repo, trong tệp nén AI-TEST-2026-12-03-log-tho.zip. Kết quả Selenium vẫn có trong pytest.log, selenium-evidence.json, báo cáo HTML và ảnh chụp.

1. Lần thử 1: pytest trong venv thật bị hỏng (`cannot import name '__version__' from '_pytest'`), A1 và A2 không chạy được (0 test). A3 backend đạt 117/117. Đã sửa venv rồi chạy lại.
2. Lần thử 2: A2 lượt 1 đạt 303/462, 149 lỗi đều do runner chưa chuẩn bị DB như CI: 142 lỗi `relation "users" does not exist` (thiếu migration backend), 7 lỗi `narrative.story_brains does not exist` (thiếu Alembic trên DB AX01). Runner đã bổ sung đúng các bước của `.github/workflows/p8-cutover.yml` và `p2-setup-provenance.yml`. DB tạm của lần dừng giữa chừng đã được xoá thủ công.
3. Lần thử 3: A2 lượt 1 đạt 445/462; 7 lỗi `relation "novels" does not exist` ở `test_entity_profile_remediation` vì DB `AX01_TEST_DATABASE_URL` mới có Alembic, chưa có migration backend. Runner bổ sung migration backend cho DB AX01. Lượt dừng ở A1 nên không còn DB tạm nào sót lại.
4. Lần thử 4: A2 lượt 1 đạt 445/462; 7 lỗi ở `test_entity_profile_remediation` (`WRITING_CONTEXT_AUTHORITY_DENIED`, `IndexError`) vì runner cho `AX01_TEST_DATABASE_URL` một DB riêng, trong khi `docs/author-experience/ax01/*/HANDOFF.md` yêu cầu nó trỏ cùng DB với `TEST_DATABASE_URL`. Runner sửa theo tài liệu; chỉ test migration có DB riêng. Lần chạy chính thức (dot1-lop-A) dùng cấu hình này; 7 lỗi còn lại được phân loại là Script test cũ (AI-T01).
5. Đợt 2, lần thử 1: B02 và B03 dừng ở bước migrate của bộ máy tạm (`JWT_ACCESS_SECRET` thiếu) vì worktree không có `backend/.env`. Wrapper tự sinh secret cho mỗi bộ máy và nạp mặc định từ `backend/.env.example` (biến của tiến trình luôn được ưu tiên, nên DB vẫn là DB tạm). Đã chạy thử khởi động một bộ máy (`scripts/ai_stack_smoke.py`) trước khi chạy lại.
6. Đợt 2, lần thử 2: B02 và B04 lỗi `REVISION_NOT_FOUND` / outbox không hoàn tất vì wrapper đặt `PLATFORM_API_BASE_URL` của ai-service là `.../api/v1`, trong khi ai-service tự nối `/internal/v1/revisions/...` và `docker-compose.yml` dùng gốc backend (`http://backend:4000`). Đã sửa theo docker-compose. Lần dừng để sót DB `ephurin_test_aib0502b_e3a739c71712` (PG + Mongo), đã xoá đúng DB đó. Trước khi chạy chính thức, chạy khô B02–B04 một lượt vào thư mục tạm ngoài bằng chứng.
7. Đợt 2, lần thử 3 (dừng ở lượt 2): lượt 1 cho kết quả như bản chính thức, riêng R10 lỗi do runner gửi `expectedVersion=1` cho chương chưa có bản nháp (backend coi là 0, trả 409) — lỗi của runner, không phải sản phẩm (Copilot vẫn trả đúng AI_001 ở cả 3 tình huống). Đã sửa runner, xoá DB `ephurin_test_aib0201a_191328bf6a0f` của lượt bị dừng, chạy lại cả đợt.
8. Đợt 3, lần thử 1 (chạy đủ 2 lượt × 2 trình duyệt, fingerprint không đổi): kết quả như bản chính thức, riêng UI-AI-07 trên Edge lỗi cả 2 lượt vì một thông báo nổi (`sc-toast`) che nút Kích hoạt (`element click intercepted`) — lỗi thời điểm của test mới viết, không phải sản phẩm. Test được sửa để đóng/đợi thông báo trước khi bấm (như người dùng); chạy lại cả đợt 3.
9. Đợt 4, lần thử 1: cả 2 lượt dừng ở stage `db-up` (`No module named alembic`): `p1_final_acceptance.py` gọi `python` trần, Windows tìm nó cạnh trình thông dịch cha (Python gốc của uv) trước PATH. Runner đặt PYTHONPATH tới site-packages của venv test (không sửa script của nhóm). Container và volume của 2 project đã được xoá (kiểm tra `docker ps -a`, `docker volume ls`: không còn).

Lần chạy chính thức đợt 4 (dot4-p1-final, 2 lượt): sau mỗi lượt runner chạy `cleanup-owned` rồi `docker compose -p <project> down -v --remove-orphans` chỉ cho project của lượt đó; sau đợt kiểm tra `docker ps -a`, `docker volume ls`, `docker network ls`: không còn tài nguyên `codex-p1-final-*`.

### Test không chạy và lý do

- `tests/test_plan_edit_postgres.py::test_plan_migration_up_down_isolated_database` và 5 test trong `tests/test_revision_provenance_timestamp_migration.py`: tự tạo DB tạm tên `p203_migration_*` và `schema_drift_test_*` (không có tiền tố `ephurin_test_`), trái quy tắc an toàn của đợt kiểm thử. Có thể chạy nếu được chấp nhận ngoại lệ.
- `tests/test_writing_cursor_postgres.py`: cần `CURSOR_POSTGRES_CONTROL_URL` trỏ vào DB điều khiển `postgres`; quy tắc an toàn không cho đặt biến DB ngoài `ephurin_test_*`, nên lớp test tự bỏ qua.
- `backend/src/modules/ai/*.live.test.ts` (4 tệp): cần LLM thật, để cho lớp D.
- Lớp D (Gemini thật): chưa chạy vì chưa có tệp `.env.demo` chứa khoá. Toàn bộ kết quả trong báo cáo này dùng LLM giả (fake) hoặc máy chủ LLM giả lập (stub 503/treo/tắt); chất lượng văn bản AI thật chưa được đánh giá.
- TC-AI-01, TC-AI-02, TC-AI-03: chưa triển khai (không có API).
- Giao diện chưa có test Selenium (lớp C) nhưng đã được kiểm qua API ở lớp B: Copilot "Hỏi AI về vùng chọn" (R10), Brainstorm (chỉ R06 phân quyền và pytest lớp A), thiết lập ban đầu (B04), story plans (B05), bộ điều khiển tự động (B06).
- p1_final chỉ chạy 2 lượt (theo yêu cầu điều chỉnh), với `--builtin-fake`.

### Có sẵn từ trước, không do đợt này tạo

- DB `ephurin_test_admin_backend_1795773219004` (từ khoảng 2026-11-28) đã có trước khi chạy; không xoá vì không phải của đợt này.
