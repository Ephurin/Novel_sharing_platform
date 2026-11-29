# Kiểm thử hệ thống 2026-11-29 (lần 4): sau khi sửa SYS_09 (HTTPS và sao lưu)

- **Mã nguồn được kiểm:** `b966bd54213a7a18b9b8abdb73579bd57568eee2` trên nhánh `claude/sys09-https-backup`. Nhánh này là nhánh kiểm thử hệ thống (main `b1b060f2`, đã có #228, #229) cộng hai commit:
  - `aa855c7a`: lớp phủ `docker-compose.prod.yml`, `web/nginx.https.conf`, `deploy/backup/*.sh`, `deploy/README.md`;
  - `b966bd54`: TC-SYS-05 đọc cấu hình mới, cùng script `scripts/verify_deploy_https_backup.py`.
- **origin/main lúc chạy:** vẫn là `b1b060f2`.
- **Thời gian (+07:00):** preflight xong 17:41; unit 17:41–17:44; suite 17:44–18:03; acceptance 18:03–18:19; kiểm chứng HTTPS/sao lưu 18:19. Cây làm việc sạch ở mọi bước.
- **Môi trường:** Windows 11, Node v24.21.0, Python 3.12.15, Edge 158 headless, PostgreSQL 16.15, MongoDB 7.0.43, nginx 1.27.5, Mailpit.
- **Dữ liệu:**
  - Mọi script ghi dữ liệu đều chạy trên DB tạm `ephurin_test_*`, và DB tạm được xoá sau khi chạy.
  - Script sao lưu chỉ đọc DB dùng chung, rồi khôi phục ra DB tạm `ephurin_test_restore_*`; DB tạm này cũng đã xoá.
  - Fingerprint DB dùng chung `c237ee6b0a56…` không đổi trước và sau mọi runner.
  - Không có mật khẩu demo trong thư mục này; đường dẫn máy và tên máy đã được che.

## Kết quả

| | Lần 3 (`eefbbcb4`, `SYSTEM-TEST-2026-11-29`) | Lần này (`b966bd54`) |
|---|---|---|
| Test case hệ thống (142) | 130 Pass, 1 Fail, 11 N/A | **131 Pass, 0 Fail, 11 N/A** |
| SRS qua API (mỗi lượt) | 85/86 (Fail TC-SYS-05) | **86/86** |
| Smoke giao diện (mỗi lượt) | 144/144 | 144/144 |
| Social (mỗi lượt) | 7 PASS + 2 NOT_APPLICABLE | 7 PASS + 2 NOT_APPLICABLE |
| Discovery (mỗi lượt) | 8/8 | 8/8 |
| Unit (6 lệnh) | 1431 pass, 0 fail | 1431 pass, 0 fail; 6/6 exit 0 |
| Acceptance Studio / Reader | 9/9, 6/6 | 9/9, 6/6 |
| Kiểm chứng HTTPS và sao lưu | — | **9/9** |

| Bước | Lệnh | Exit | Số liệu |
|---|---|---|---|
| unit / web-typecheck, backend-typecheck | `npm run typecheck` | 0, 0 | — |
| unit / web-logic | `npx tsx --test tests/*.test.{mjs,ts}` | 0 | 247 pass |
| unit / backend-isolated | `npm run test:isolated` | 0 | 510 pass, 0 fail, 19 skip |
| unit / ai-service-pytest | `python -m pytest -q` | 0 | 664 pass, 42 skip |
| unit / e2e-refusal | `python -m unittest scripts/test_e2e_isolated_stack.py` | 0 | 10 test OK |
| suite / SRS ×2 | `scripts/run_srs_acceptance_e2e.py` | 0, 0 | 86/86 mỗi lượt |
| suite / smoke ×2 | `scripts/run_ui_smoke_matrix_e2e.py` | 0, 0 | 144/144 mỗi lượt |
| suite / social ×2 | `scripts/run_reader_social_comment_preferences_e2e.py` | 0, 0 | 7 PASS + 2 NOT_APPLICABLE |
| suite / discovery ×2 | `scripts/run_reader_discovery_reading_state_e2e.py` | 0, 0 | 8/8 |
| acceptance / Studio, Reader | `node scripts/run_pr86_review_acceptance.mjs`, `node scripts/run_reader_acceptance.mjs` | 0, 0 | 9/9 và 6/6 bước |
| HTTPS và sao lưu | `python scripts/verify_deploy_https_backup.py` | 0 | 9/9 |

## SYS_09 (TC-SYS-05): từ Fail sang Pass

**Runner SRS** (`TC-SYS-05`, cả 2 lượt) đọc cấu hình và thấy đủ 8 điều kiện:
- `listen 443 ssl` và cặp chứng chỉ, khoá;
- `return 301 https://`, HSTS;
- `docker-compose.prod.yml` gắn `nginx.https.conf`;
- có dịch vụ `postgres-backup` (pg_dump) và `mongo-backup` (mongodump);
- có xoá bản sao lưu cũ (`BACKUP_KEEP_DAYS`).

**Chạy thật** (`deploy-https-backup/summary.json`): nginx 1.27.5 của image web, chứng chỉ tự ký cho `localhost`, backend giả trả lại header nó nhận được.

| Kiểm tra | Kết quả |
|---|---|
| HTTPS-01 `nginx -t` | syntax is ok |
| HTTPS-02 `http://…/novels?page=2` | 301 → `https://localhost/novels?page=2` |
| HTTPS-03 `/.well-known/acme-challenge/probe` qua HTTP | 200, đúng nội dung (không bị chuyển hướng) |
| HTTPS-04 TLS | TLS 1.3, ALPN `h2`; client chỉ TLS 1.2 cũng kết nối được; chứng chỉ được xác minh |
| HTTPS-05 `/stories/some-slug` qua HTTPS | 200, trả trang SPA, `Strict-Transport-Security: max-age=31536000` |
| HTTPS-06 `/api/v1/health` qua HTTPS | backend nhận `/api/v1/health` với `X-Forwarded-Proto: https`; có HSTS |
| BACKUP-01 PostgreSQL | dump 663 KB; khôi phục 57 bảng, 4.392 dòng, hash từng bảng trùng nguồn; bản giả 10 ngày tuổi bị xoá; không còn file `.part` |
| BACKUP-02 MongoDB | archive 4 KB; khôi phục 5 collection, 41 document, hash trùng nguồn; bản cũ bị xoá |
| SAFETY-01 | fingerprint DB dùng chung trước = sau |

Phần chưa kiểm được ở local:
- **Chứng chỉ Let's Encrypt thật:** cần tên miền công khai.
- **Uptime 99,9%:** cần giám sát từ bên ngoài.
- **Lưu bản sao lưu ra ngoài máy chủ:** `deploy/README.md` có ghi phải chép `backups/` ra nơi khác, nhưng chưa có script tự động.

## 11 dòng N/A (không đổi so với lần 3)

| Nhóm | Dòng |
|---|---|
| Chưa có trong mã nguồn | READ_19 (Redis), AI_01, AI_02, AI_03 (gợi ý tag/thể loại, phân tích văn phong), SOC_17 (gửi push FCM) |
| Giao diện mới đã bỏ nút Thích truyện | SOC_10, SOC_11 (API thích vẫn Pass ở TC-SOC-09) |
| Cần dịch vụ ngoài | AUTH_14 (Google OAuth client thật) |
| Kiểm được nhưng cần dựng thêm | AI_05 (ai-service trong stack tạm), UI_15 (app di động qua `expo start --web`), SYS_08 (đo tải bằng Locust) |

## Tệp trong thư mục

| Đường dẫn | Nội dung |
|---|---|
| `system-test-report.xlsx` | Workbook: Dashboard, System_Test_Report, 10 sheet FeatureTest_*, Unit_Tests, UI_Acceptance, Defects (trống), Traceability, Run_Info |
| `BAO_CAO_KIEM_THU.docx` | Báo cáo kiểm thử (Word): 17 bảng, 6 hình |
| `deploy-https-backup/` | `summary.json` (9 kiểm tra, chi tiết từng kiểm tra) và `commands.log` (lệnh docker đã chạy) |
| `main-head/` | Manifest, log, evidence của từng runner, ảnh chụp |
| `unit/`, `ci-acceptance/`, `logs/` | Log và tóm tắt của các bước unit, acceptance, suite và workbook |
| `report-notes.json` | Phần lời của báo cáo Word; mọi con số do script tính |
| `workbook-summary.json`, `report-figures/` | Dữ liệu trung gian và biểu đồ |

Ảnh `main-head/screenshots/social-interact-e2-preferences-not-synced.png` được chép tay từ thư mục tạm của lượt social thứ 2 (17:49), vì bước suite chưa tự chép ảnh này.

Các lần chạy trước: `../SYSTEM-TEST-2026-11-27-2/` (lần 1), `../SYSTEM-TEST-2026-11-28/` (lần 2), `../SYSTEM-TEST-2026-11-29/` (lần 3, 1 Fail).
