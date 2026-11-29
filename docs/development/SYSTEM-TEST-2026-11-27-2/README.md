# Kiểm thử hệ thống 2026-11-27

- **Mã nguồn được kiểm:** `f9d8ae4e8ce0add8ee0d3abd22e0a9ce8a938d34` trên nhánh `claude/system-test-2026-11-27`. Đây là main `6c81bb18` cộng một commit chỉ sửa script kiểm thử và `docs/testing/srs-test-cases.md`, nên mã sản phẩm giống hệt `6c81bb18`.
- **origin/main đã tiến tới `5af72dad` trong lúc chạy.** Các thay đổi đó, gồm PR #229 (thanh công cụ của IDE tác giả trên điện thoại), không nằm trong lần kiểm thử này.
- **Thời gian:** unit xong lúc 18:35, suite từ 18:35 đến 18:54, acceptance xong lúc 19:10 (+07:00). Cây làm việc sạch ở cả ba bước: `git_dirty_tracked=false`, `cleanSource=true`.
- **Môi trường:** Windows 11, Node v24.21.0, Python 3.12.15, Microsoft Edge 158 headless, PostgreSQL 16.15 và MongoDB 7.0.43 chạy trong Docker, Mailpit (profile `dev-mail`).
- **Dữ liệu:** mọi script ghi dữ liệu đều chạy trên DB tạm `ephurin_test_*`, và DB tạm được xoá sau khi chạy. DB dùng chung `ephurin` chỉ được đọc để lấy fingerprint; fingerprint `c237ee6b0a56…` giống nhau trước và sau mọi runner. Mật khẩu demo chỉ truyền qua biến môi trường và không có trong thư mục này.

## Kết quả

| Kết quả | Số liệu |
|---|---|
| Test case hệ thống (workbook) | **142: 121 Pass, 5 Fail, 16 N/A** |
| Kiểm tra SRS qua API | 83/83 ở cả 2 lượt (bản 31/10: 60/71) |
| Smoke giao diện | 120/138 ở cả 2 lượt |
| Social, discovery | Pass ở cả 2 lượt |
| Unit và tích hợp | 1423 test pass, 1 fail, 61 skip |
| Bộ test trình duyệt được bảo trì | Studio 9/9 bước và Reader 6/6 bước pass, chạy từ worktree sạch đúng SHA |

| Bước | Lệnh | Exit | Số liệu |
|---|---|---|---|
| unit / web-typecheck | `npm run typecheck` (web) | 0 | — |
| unit / backend-typecheck | `npm run typecheck` (backend) | 0 | — |
| unit / web-logic | `npx tsx --test tests/*.test.{mjs,ts}` (23 file, không cần trình duyệt) | 0 | 247 pass |
| unit / backend-isolated | `npm run test:isolated` | **1** | 502 pass, 1 fail, 19 skip |
| unit / ai-service-pytest | `python -m pytest -q` | 0 | 664 pass, 42 skip |
| unit / e2e-refusal | `python -m unittest scripts/test_e2e_isolated_stack.py` | 0 | 10 test OK |
| suite / social ×2 | `scripts/run_reader_social_comment_preferences_e2e.py` | 0, 0 | 6 PASS + 2 NOT_APPLICABLE mỗi lượt |
| suite / discovery ×2 | `scripts/run_reader_discovery_reading_state_e2e.py` | 0, 0 | 8/8 checkpoint mỗi lượt |
| suite / smoke ×2 | `scripts/run_ui_smoke_matrix_e2e.py` | 1, 1 | 120/138 mỗi lượt |
| suite / SRS ×2 | `scripts/run_srs_acceptance_e2e.py` | 0, 0 | 83/83 mỗi lượt |
| acceptance / Studio | `node scripts/run_pr86_review_acceptance.mjs` | 0 | 9 bước exit 0 (8 file browser test) |
| acceptance / Reader | `node scripts/run_reader_acceptance.mjs` | 0 | 6 bước exit 0 (21 file browser test, 182 test Postgres; đã xác minh DB tạm bị xoá) |

## Các Fail và nguyên nhân

Chi tiết từng Fail nằm trong sheet `Defects` và file `fail-causes.json`.

- **Lỗi sản phẩm (4 dòng, cùng một lỗi):** READ_01–03 và UI_14. Trong bảng Tùy chỉnh đọc, nút ▼ của các ô số (Cỡ chữ, Lề hai bên, Giãn dòng) nằm dưới ô nhập. Lỗi lặp lại ở cả 6 tổ hợp 375/390/1440 px × sáng/tối, ở cả hai lượt. Giá trị vẫn lưu được. Xem ảnh `main-head/screenshots/smoke-375-light-reader-chapter-prose-sepia.png`.
- **Môi trường (2 dòng, cùng một nguyên nhân):** SYS_07 và lệnh unit `backend-isolated`. Test `writing-drafts.postgres.test.ts` cần schema `narrative` (do migration của ai-service tạo), nhưng `run-isolated-tests.mjs` không tạo schema này.
- **Script test cũ:** không còn dòng nào. Ở lần chạy mốc trên main (`main-head-baseline/`), smoke chỉ đạt 6/138, còn social và discovery dừng ở bước đăng nhập. Nguyên nhân là giao diện độc giả đã làm lại và URL đổi sang tiếng Việt (#224). Commit `f9d8ae4e` sửa cách tìm phần tử và đường dẫn, giữ nguyên điều kiện kiểm tra. Social Interact-B/C (nút Thích truyện) ghi NOT_APPLICABLE vì giao diện mới không còn nút này; script kiểm tra rằng trang thật sự không có nút, và API thích vẫn được kiểm ở TC-SOC-09.
- **Chưa triển khai và không chạy được ở local:** 16 dòng N/A, mỗi dòng ghi lý do: OAuth (cần Google client thật, Facebook chưa có), Redis, FCM, LLM thật, tải 10.000 người dùng, hạ tầng production, app di động, chèn lỗi DB, kịch bản UI admin.
- **Phát hiện thêm, không thuộc test case nào:** với phông Georgia, chữ có hai dấu (ầ, ắ, ế) hiển thị tách rời. Văn bản seed đã ở dạng NFC, nên nguyên nhân là phông.

## Thay đổi môi trường so với lần chạy mốc

- **`PAYMENT_GATEWAY=mock` cho stack tạm.** File `backend/.env` của máy chạy đặt `vnpay`, nên webhook nạp giả trả 404 và TC-PAY-02 Fail ở lần mốc. Biến môi trường của tiến trình được ưu tiên hơn `.env`, và file `.env` không bị sửa.
- **`LIVE_FREE_TIER_ENABLED=false`, `LIVE_UPSTREAM_FORWARDING=false`:** đây là giá trị an toàn mà fixture `writing-drafts` yêu cầu.
- **pytest dùng `--basetemp` ngoài repo:** `ai-service/.pytest_tmp` có file được git theo dõi, nên dùng thư mục mặc định sẽ làm bẩn cây làm việc.
- **Admin thứ hai cho TC-ADM-06 và TC-ADM-09:** main cấm admin tự đảo quyết định của mình (`SANCTION_SELF_REVERSE`), nên các ca này dùng một admin thứ hai tạo trong DB tạm.

## Tệp trong thư mục

| Đường dẫn | Nội dung |
|---|---|
| `system-test-report.xlsx` | Workbook gồm: Dashboard, System_Test_Report, 10 sheet FeatureTest_* theo mẫu môn học (cột B…AC, thêm AD…AG), Unit_Tests, UI_Acceptance, Defects, Traceability, Run_Info |
| `BAO_CAO_KIEM_THU.docx` | Báo cáo kiểm thử (Word): 10 mục, 18 bảng, 7 hình |
| `main-head/` | Manifest, log, evidence JSON của từng runner và ảnh chụp của lần chạy chính |
| `main-head-baseline/` | Lần chạy mốc với script cũ trên main `6c81bb18` |
| `unit/` | `summary.json` và log của 6 lệnh unit |
| `ci-acceptance/` | Manifest, log và ảnh chụp của bộ Studio và Reader |
| `fail-causes.json`, `report-notes.json` | Phân loại Fail và phần lời của báo cáo Word; phần này viết tay sau khi đọc log, mọi con số do script tính |
| `workbook-summary.json`, `report-figures/` | Dữ liệu trung gian builder Excel ghi ra cho script Word, và các biểu đồ |

## Chạy lại

Cần Docker Desktop đang chạy, `docker compose --profile dev-mail up -d postgres mongodb mailpit`, và đã tắt dev server ở cổng 4000/5173/8000.

```powershell
$env:EPHURIN_E2E_DEMO_PASSWORD = '<lấy từ backend/src/scripts/seed-sample-stories.ts>'
$env:PAYMENT_GATEWAY = 'mock'; $env:LIVE_FREE_TIER_ENABLED = 'false'; $env:LIVE_UPSTREAM_FORWARDING = 'false'
python scripts/run_e2e_evidence_suite.py --label system-test --out <thư mục>/main-head
python scripts/build_system_test_report.py --manifest <thư mục>/main-head/manifest.json --unit-summary <thư mục>/unit/summary.json --acceptance <thư mục>/ci-acceptance --causes <thư mục>/fail-causes.json --out <thư mục>/system-test-report.xlsx
python scripts/build_system_test_word.py --evidence <thư mục> --out <thư mục>/BAO_CAO_KIEM_THU.docx
```
