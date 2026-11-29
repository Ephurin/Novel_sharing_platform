# Kiểm thử hệ thống 2026-11-29: chạy lại sau khi gộp main b1b060f2

- **Mã nguồn được kiểm:** `eefbbcb4ff9b467aa52db461f5fb92b02a76d8ed` trên nhánh `claude/system-test-2026-11-27`. Đây là main `b1b060f2` (đã có PR #228 rà soát bố cục và PR #229 thanh công cụ IDE trên điện thoại) cộng các commit của nhánh:
  - script kiểm thử và danh mục test case;
  - hai bản sửa trong mã: `04a533da` (CSS bảng Tùy chỉnh đọc) và `6848e8ff` (script chạy test backend).
- **origin/main lúc chạy:** vẫn là `b1b060f2`, nên lần chạy này đã bao gồm toàn bộ main.
- **Thời gian (+07:00, 2026-11-29):** unit 15:26–15:29, suite 15:29–15:48, acceptance 15:48–16:03. Cây làm việc sạch ở mọi bước.
- **Môi trường:** Windows 11, Node v24.21.0, Python 3.12.15, Edge 158 headless, PostgreSQL 16.15, MongoDB 7.0.43, Mailpit.
- **Dữ liệu:** mọi script ghi dữ liệu đều chạy trên DB tạm `ephurin_test_*`, và DB tạm được xoá sau khi chạy. Fingerprint DB dùng chung `c237ee6b0a56…` không đổi trước và sau mọi runner. Mật khẩu demo không có trong thư mục này; đường dẫn máy và tên máy trong log đã được che.

## Kết quả

| | Lần 2 (`ded96f39`, `SYSTEM-TEST-2026-11-28`) | Lần này (`eefbbcb4`) |
|---|---|---|
| Test case hệ thống | 142: 130 Pass, 0 Fail, 12 N/A | **142: 130 Pass, 1 Fail, 11 N/A** |
| SRS qua API (mỗi lượt) | 85/85 | 85/86 (thêm TC-SYS-05, Fail) |
| Smoke giao diện (mỗi lượt) | 144/144 | 144/144 |
| Social (mỗi lượt) | 7 PASS + 2 NOT_APPLICABLE | 7 PASS + 2 NOT_APPLICABLE |
| Discovery (mỗi lượt) | 8/8 | 8/8 |
| Unit (6 lệnh) | 1431 pass, 0 fail | **1431 pass, 0 fail**; 6/6 exit 0 |
| Acceptance Studio / Reader | 9/9, 6/6 | 9/9, 6/6 (DB tạm đã được xác minh là xoá) |

| Bước | Lệnh | Exit | Số liệu |
|---|---|---|---|
| unit / web-typecheck, backend-typecheck | `npm run typecheck` | 0, 0 | — |
| unit / web-logic | `npx tsx --test tests/*.test.{mjs,ts}` (23 file) | 0 | 247 pass |
| unit / backend-isolated | `npm run test:isolated` | 0 | 510 pass, 0 fail, 19 skip |
| unit / ai-service-pytest | `python -m pytest -q` | 0 | 664 pass, 42 skip |
| unit / e2e-refusal | `python -m unittest scripts/test_e2e_isolated_stack.py` | 0 | 10 test OK |
| suite / SRS ×2 | `scripts/run_srs_acceptance_e2e.py` | 1, 1 | 85/86 mỗi lượt; Fail duy nhất là TC-SYS-05 |
| suite / smoke ×2 | `scripts/run_ui_smoke_matrix_e2e.py` | 0, 0 | 144/144 mỗi lượt |
| suite / social ×2 | `scripts/run_reader_social_comment_preferences_e2e.py` | 0, 0 | 7 PASS + 2 NOT_APPLICABLE |
| suite / discovery ×2 | `scripts/run_reader_discovery_reading_state_e2e.py` | 0, 0 | 8/8 |
| acceptance / Studio, Reader | `node scripts/run_pr86_review_acceptance.mjs`, `node scripts/run_reader_acceptance.mjs` | 0, 0 | 9/9 và 6/6 bước |

PR #228 sửa CSS nút và thanh điều hướng. Smoke vẫn đạt 144/144 ở cả 6 tổ hợp 375/390/1440 px × sáng/tối, nên PR này không làm hỏng test giao diện nào.

## Thay đổi so với lần 2

**SYS_09 (TC-SYS-05) chuyển từ N/A sang Fail.**
- Runner SRS giờ đọc `web/nginx.conf` và các file `docker-compose*.yml` (commit `eefbbcb4`).
- Kết quả: chỉ có `listen 80`; không có `listen 443 ssl` hay `ssl_certificate`; không có dịch vụ sao lưu DB.
- Nhóm nguyên nhân: **Chưa triển khai** (cấu hình production). Đây không phải lỗi của chức năng đang chạy.
- Uptime 99,9% không đo được ở local, nên chỉ ghi lại, không kết luận.
- Đề xuất xử lý nằm trong `fail-causes.json` và sheet `Defects`.

## 11 dòng N/A còn lại

| Nhóm | Dòng |
|---|---|
| Chưa có trong mã nguồn | READ_19 (Redis), AI_01 (gợi ý tag/tiêu đề), AI_02 (gợi ý thể loại), AI_03 (phân tích văn phong), SOC_17 (gửi push FCM; mới có phần đăng ký token) |
| Giao diện mới đã bỏ nút Thích truyện | SOC_10, SOC_11 (API thích vẫn Pass ở TC-SOC-09) |
| Cần dịch vụ ngoài | AUTH_14 (Google OAuth client thật; Facebook chưa có) |
| Kiểm được nhưng cần dựng thêm, để PR sau | AI_05 (ai-service trong stack tạm, LLM giả), UI_15 (app di động qua `expo start --web`), SYS_08 (số đo tải local bằng Locust) |

## Tệp trong thư mục

| Đường dẫn | Nội dung |
|---|---|
| `system-test-report.xlsx` | Workbook: Dashboard, System_Test_Report, 10 sheet FeatureTest_* theo mẫu (B…AC, thêm AD…AG), Unit_Tests, UI_Acceptance, Defects, Traceability, Run_Info |
| `BAO_CAO_KIEM_THU.docx` | Báo cáo kiểm thử (Word): 10 mục, 18 bảng, 6 hình |
| `main-head/` | Manifest, log, evidence của từng runner, ảnh chụp |
| `unit/`, `ci-acceptance/`, `logs/` | Log và tóm tắt của các bước unit, acceptance, suite và workbook |
| `fail-causes.json` | Phân loại và đề xuất cho SYS_09 |
| `report-notes.json` | Phần lời của báo cáo Word; mọi con số do script tính |
| `workbook-summary.json`, `report-figures/` | Dữ liệu trung gian và biểu đồ |

Các lần chạy trước: `../SYSTEM-TEST-2026-11-27-2/` (lần 1, 5 Fail) và `../SYSTEM-TEST-2026-11-28/` (lần 2, 0 Fail, trước khi gộp main mới).
