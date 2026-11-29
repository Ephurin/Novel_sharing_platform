# Kiểm thử hệ thống 2026-11-28: chạy lại sau khi sửa lỗi

- **Mã nguồn được kiểm:** `ded96f39b10c693481c25bf191ca320fc723ef80`, nhánh `claude/system-test-2026-11-27`. Đây là main `6c81bb18` cộng các commit của nhánh: script kiểm thử, danh mục test case, và hai bản sửa lỗi `04a533da` (CSS bảng Tùy chỉnh đọc) và `6848e8ff` (script chạy test backend).
- **origin/main đã tiến tới `b1b060f2` trong lúc chạy.** Main có thêm PR #229 (thanh công cụ IDE trên điện thoại) và PR #228 (rà soát bố cục, sửa `storycraft.css` và thanh điều hướng). Hai PR này **không nằm trong lần kiểm thử** này. Cần rebase nhánh lên main mới và chạy lại trước khi gộp.
- **Thời gian:** unit xong lúc 23:30, suite từ 23:30 đến 23:51 (2026-11-28), acceptance xong lúc 00:09 (2026-11-29, +07:00). Cây làm việc sạch ở cả ba bước.
- **Môi trường:** giống lần chạy trước (Windows 11, Node v24.21.0, Python 3.12.15, Edge 158 headless, PostgreSQL 16.15, MongoDB 7.0.43, Mailpit).
- **Dữ liệu:** mọi script ghi dữ liệu đều chạy trên DB tạm `ephurin_test_*`, và DB tạm được xoá sau khi chạy. Fingerprint DB dùng chung là `c237ee6b0a56…`, không đổi trước và sau mọi runner. Mật khẩu demo không có trong thư mục này.

## Kết quả

| | Lần trước (`f9d8ae4e`, thư mục `SYSTEM-TEST-2026-11-27-2`) | Lần này (`ded96f39`) |
|---|---|---|
| Test case hệ thống | 142: 121 Pass, 5 Fail, 16 N/A | **142: 130 Pass, 0 Fail, 12 N/A** |
| SRS qua API (mỗi lượt) | 83/83 | 85/85 |
| Smoke giao diện (mỗi lượt) | 120/138 | 144/144 |
| Social (mỗi lượt) | 6 PASS + 2 NOT_APPLICABLE | 7 PASS + 2 NOT_APPLICABLE |
| Discovery (mỗi lượt) | 8/8 | 8/8 |
| Unit (6 lệnh) | 1423 pass, 1 fail, 61 skip | **1431 pass, 0 fail**, 61 skip; 6/6 exit 0 |
| Acceptance Studio / Reader | 9/9, 6/6 | 9/9, 6/6 (21 file browser test, đã xác minh DB tạm bị xoá) |

| Bước | Lệnh | Exit | Số liệu |
|---|---|---|---|
| unit / web-typecheck, backend-typecheck | `npm run typecheck` | 0, 0 | — |
| unit / web-logic | `npx tsx --test tests/*.test.{mjs,ts}` | 0 | 247 pass |
| unit / backend-isolated | `npm run test:isolated` (giờ có thêm migration Alembic của ai-service) | 0 | 510 pass, 0 fail, 19 skip |
| unit / ai-service-pytest | `python -m pytest -q` | 0 | 664 pass, 42 skip |
| unit / e2e-refusal | `python -m unittest scripts/test_e2e_isolated_stack.py` | 0 | 10 test OK |
| suite / SRS ×2 | `scripts/run_srs_acceptance_e2e.py` | 0, 0 | 85/85 mỗi lượt |
| suite / smoke ×2 | `scripts/run_ui_smoke_matrix_e2e.py` | 0, 0 | 144/144 mỗi lượt |
| suite / social ×2 | `scripts/run_reader_social_comment_preferences_e2e.py` | 0, 0 | 7 PASS + 2 NOT_APPLICABLE |
| suite / discovery ×2 | `scripts/run_reader_discovery_reading_state_e2e.py` | 0, 0 | 8/8 |
| acceptance / Studio, Reader | `node scripts/run_pr86_review_acceptance.mjs`, `node scripts/run_reader_acceptance.mjs` | 0, 0 | 9/9 và 6/6 bước |

## Đã sửa so với lần trước

| Fail cũ | Nguyên nhân | Sửa |
|---|---|---|
| READ_01–03, UI_14 | Lỗi sản phẩm: trong modal Tùy chỉnh đọc, nút tăng/giảm của ô số nhận `min-height: 36px` dành cho mọi nút trong modal, cao gấp đôi ô nhập | `04a533da`: áp ngoại lệ `min-height: 0` cho nút nằm trong ô nhập ở cả `.sc-animated-modal-body` (`web/src/theme/refinements.css`) |
| SYS_07 và unit `backend-isolated` | Môi trường: `writing-drafts.postgres.test.ts` cần schema `narrative`, nhưng `run-isolated-tests.mjs` chỉ chạy migration backend | `6848e8ff`: khi có Python với Alembic, script chạy thêm `alembic upgrade head` của ai-service trên cùng DB tạm; hai cờ `LIVE_*` mặc định là `false` |

Bốn dòng N/A cũ giờ đã thành test thật và đều Pass:

| Dòng | Test case | Cách kiểm |
|---|---|---|
| READ_18 | TC-READ-04 | Trình duyệt trả 500 cho lần lưu tùy chỉnh; bảng báo "Chưa đồng bộ"; Thử lại thì lưu được |
| PAY_15 | TC-PAY-06 | Trigger gây lỗi ở bước ghi cuối của giao dịch mở khoá; rollback toàn bộ |
| ADM_10 | TC-ADM-07 | Hộp thoại cảnh báo khi gỡ truyện, kiểm ở cả 6 tổ hợp |
| AI_04 | TC-AI-04 | Writing Copilot với nhà cung cấp LLM giả trả lời hợp lệ |

## 12 dòng N/A còn lại

Không dòng nào trong số này chạy được thật trên máy local, nên không có dòng nào ghi Pass:

| Nhóm | Dòng |
|---|---|
| Chưa triển khai trong mã nguồn | READ_19 (Redis), AI_01 (gợi ý tag/tiêu đề), AI_02 (gợi ý thể loại), AI_03 (phân tích văn phong) |
| Giao diện mới đã bỏ nút Thích truyện | SOC_10, SOC_11 (API thích vẫn Pass ở TC-SOC-09) |
| Cần hạ tầng hoặc dịch vụ ngoài | AUTH_14 (Google OAuth client thật; Facebook chưa có), SOC_17 (FCM), AI_05 (ai-service chạy cùng stack), UI_15 (app di động), SYS_08 (tải 10.000 người dùng), SYS_09 (HTTPS, sao lưu, uptime production) |

**Phát hiện thêm, không thuộc test case nào:** với phông Georgia, chữ có hai dấu tiếng Việt hiển thị tách rời. Văn bản seed đã ở dạng NFC, nên nguyên nhân là phông. Lỗi này chưa sửa, vì các test hiện tại đang chọn Georgia.

## Tệp trong thư mục

| Đường dẫn | Nội dung |
|---|---|
| `system-test-report.xlsx` | Workbook: Dashboard, System_Test_Report, 10 sheet FeatureTest_* theo mẫu (B…AC, thêm AD…AG), Unit_Tests, UI_Acceptance, Defects (trống), Traceability, Run_Info |
| `BAO_CAO_KIEM_THU.docx` | Báo cáo kiểm thử (Word): 10 mục, 17 bảng, 6 hình |
| `main-head/` | Manifest, log, evidence của từng runner, ảnh chụp. `social-interact-e2-preferences-not-synced.png` được chép từ evidence của `social_run_1` |
| `unit/`, `ci-acceptance/` | Log và tóm tắt của bước unit và acceptance |
| `fail-causes.json` | `{}`: không còn Fail |
| `report-notes.json` | Phần lời của báo cáo Word; mọi con số do script tính |
| `workbook-summary.json`, `report-figures/` | Dữ liệu trung gian và biểu đồ |

Lần chạy mốc với script cũ trên main (`main-head-baseline/`) và lần chạy có 5 Fail nằm ở `../SYSTEM-TEST-2026-11-27-2/`.
