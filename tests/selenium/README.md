# Bộ kiểm thử giao diện Selenium (pytest + Page Object Model)

33 test giao diện chạy trên trình duyệt thật (Chrome hoặc Edge) qua Selenium WebDriver, theo các test case trong SRS.

## Cấu trúc

| Đường dẫn | Nội dung |
|---|---|
| `conftest.py` | Dựng bộ máy tạm (DB `ephurin_test_*`, API, bản build web), mở trình duyệt, chụp ảnh sau mỗi test, ghi `selenium-evidence.json` |
| `support.py` | Tài khoản seed, đánh dấu mã SRS (`@case`), ghi bước (`step`) cho Allure và file bằng chứng |
| `pages/` | Page Object: `auth.py` (đăng nhập, đăng ký, mã 8 số, thanh điều hướng), `reader.py` (tìm kiếm, danh mục, chương, ví, lịch sử, trang tác giả), `staff.py` (Studio, quản trị, kiểm duyệt) |
| `test_auth.py` | TC-AUTH-01/02/03/04/06/07/14, đăng xuất |
| `test_reading.py` | TC-READ-05/06/07/09/10/14, TC-SYS-01, TC-NOV-12 |
| `test_social.py` | TC-SOC-01/02/03/07/11 |
| `test_payment.py` | TC-PAY-01/02/04/05 |
| `test_studio_admin.py` | TC-NOV-01/03/13, TC-MOD-02/08, TC-AUTH-11, TC-ADM-01 |
| `test_responsive.py` | Giao diện điện thoại 390×844 (bổ sung) |

## Chuẩn bị

- Docker đang chạy PostgreSQL và MongoDB (`docker compose up -d postgres mongodb`) và Mailpit (`docker compose --profile dev-mail up -d mailpit`).
- `npm ci` trong `backend/` và `web/`.
- Python có `selenium>=4.20`, `pytest`, `pytest-html`, `allure-pytest`, `psycopg`, `pymongo`, `httpx`. Selenium Manager tự tải ChromeDriver/EdgeDriver khớp với trình duyệt.

## Chạy

```powershell
$env:EPHURIN_ALLOW_TEST_DB_MUTATIONS = '1'
$env:EPHURIN_E2E_DEMO_PASSWORD = '<mật khẩu tài khoản demo trong seed>'
python -m pytest -c tests/selenium/pytest.ini --rootdir tests/selenium tests/selenium --browser chrome --evidence-dir out/chrome --html out/chrome/report.html --alluredir out/chrome/allure-results
```

- `--browser edge` để chạy trên Microsoft Edge, `--headed` để thấy cửa sổ trình duyệt.
- `-k "TC-PAY or payment"` để chạy một nhóm test.
- Tổng hợp hai trình duyệt: `python scripts/build_selenium_summary.py out` (cần `out/chrome` và `out/edge`).
- Báo cáo Allure (cần Java và Allure CLI): `allure serve out/chrome/allure-results`.

## An toàn dữ liệu

- Mỗi lần chạy tạo DB tạm riêng và xoá khi kết thúc; DB dùng chung `ephurin` chỉ được đọc fingerprint trước và sau, phải không đổi.
- Email đăng ký chỉ đi vào Mailpit trên máy. Mật khẩu demo lấy từ biến môi trường và bị che (`***`) trong mọi file bằng chứng.
- Tiền điều kiện duy nhất ghi thẳng vào DB tạm: một luật lọc từ khoá `srs-blocked-term` (giống bộ kiểm thử SRS) để kiểm TC-SOC-02/03.
