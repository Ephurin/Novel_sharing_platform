"""Đăng ký (mã 8 số qua email), đăng nhập, đăng xuất."""

import time
import uuid

from pages.auth import Header, LoginPage, Mailpit, RegisterPage
from pages.base import BasePage
from support import NEW_ACCOUNT_PASSWORD, READER, actual, case, expect, step

FEATURE = "Xác thực"


def new_identity():
    user = "sel" + uuid.uuid4().hex[:8]
    # Only @gmail.com is accepted by the form; the mail is captured by the local Mailpit and never leaves the machine.
    return user, f"storycraft.selenium.{user}@gmail.com"


def users_with(app, username: str, email: str) -> int:
    return app.sql("SELECT count(*) FROM users WHERE username = %s OR email = %s", (username, email))[0][0]


def rejected_without_account(app, page: RegisterPage, username: str, email: str) -> str:
    time.sleep(2)
    assert "Xác nhận email" not in page.body(), "form vẫn chuyển sang bước xác nhận email"
    messages = page.form_errors()
    native = page.driver.execute_script(
        "return [...document.querySelectorAll('form input')].filter(i=>!i.checkValidity()).map(i=>i.validationMessage).join(' | ')")
    assert messages or native, "không có thông báo lỗi nào trên form"
    assert users_with(app, username, email) == 0, "tài khoản vẫn được tạo trong DB"
    return " | ".join(part for part in (messages, native) if part)


@case("TC-AUTH-01", "Đăng ký hợp lệ, xác nhận bằng mã 8 số qua email", "Khách", FEATURE)
def test_register_with_email_code(driver, app):
    user, email = new_identity()
    page = RegisterPage(driver, app.web)
    expect("Gửi mã xác nhận qua email; nhập đúng mã thì tạo tài khoản READER và đăng nhập luôn")
    with step("Mở /dang-nhap, chọn tab Đăng ký"):
        page.open_form()
    with step(f"Nhập tên đăng nhập {user}, mật khẩu mạnh hai lần, email {email}"):
        page.fill(user, NEW_ACCOUNT_PASSWORD, NEW_ACCOUNT_PASSWORD, email)
    with step("Bấm Tạo tài khoản"):
        page.submit()
        page.wait_verify_screen(email)
    with step("Lấy mã 8 số trong hộp thư thử Mailpit"):
        code = Mailpit(app.mailpit).code_for(email)
    with step("Chọn Dùng mã 8 số, nhập mã, bấm Xác nhận bằng mã"):
        page.use_code(code)
        page.wait_path("/")
        page.wait(lambda d: page.role() == "READER", 15, "vai trò READER")
    role = app.sql("SELECT role FROM users WHERE username = %s", (user,))
    assert role and role[0][0] == "READER", f"DB không có tài khoản READER cho {user}: {role}"
    actual(f"Màn Xác nhận email hiện ra, mã 8 số đến Mailpit; xác nhận xong vào trang chủ, vai trò READER (DB: {role[0][0]})")


@case("TC-AUTH-14", "Nhập sai mã xác nhận bị từ chối", "Khách", FEATURE)
def test_register_wrong_code(driver, app):
    user, email = new_identity()
    page = RegisterPage(driver, app.web)
    expect("Báo mã không đúng, chưa tạo tài khoản")
    with step("Đăng ký tài khoản mới tới bước Xác nhận email"):
        page.open_form()
        page.fill(user, NEW_ACCOUNT_PASSWORD, NEW_ACCOUNT_PASSWORD, email)
        page.submit()
        page.wait_verify_screen(email)
        real = Mailpit(app.mailpit).code_for(email)
    wrong = "00000000" if real != "00000000" else "11111111"
    with step(f"Chọn Dùng mã 8 số, nhập mã sai {wrong}"):
        page.use_code(wrong)
        page.wait(lambda d: page.form_errors() or page.toasts(), 15, "thông báo mã sai")
    message = page.form_errors() or " | ".join(page.toasts())
    assert page.path().startswith("/dang-nhap"), f"đã rời trang xác nhận: {page.path()}"
    assert users_with(app, user, email) == 0, "tài khoản vẫn được tạo"
    actual(f"Báo lỗi: \"{message}\"; vẫn ở bước xác nhận, DB chưa có tài khoản")


@case("TC-AUTH-02", "Email sai định dạng bị từ chối", "Khách", FEATURE)
def test_register_invalid_email(driver, app):
    user, _ = new_identity()
    email = f"{user}.gmail.com"
    page = RegisterPage(driver, app.web)
    expect("Form báo email không hợp lệ, không tạo tài khoản")
    with step(f"Mở tab Đăng ký, nhập email sai định dạng \"{email}\""):
        page.open_form()
        page.fill(user, NEW_ACCOUNT_PASSWORD, NEW_ACCOUNT_PASSWORD, email)
    with step("Bấm Tạo tài khoản"):
        page.submit()
    actual(f"Bị chặn: {rejected_without_account(app, page, user, email)}")


@case("TC-AUTH-03", "Mật khẩu yếu bị từ chối", "Khách", FEATURE)
def test_register_weak_password(driver, app):
    user, email = new_identity()
    page = RegisterPage(driver, app.web)
    expect("Form báo mật khẩu chưa đủ mạnh, không tạo tài khoản")
    with step("Mở tab Đăng ký, nhập mật khẩu yếu \"123456\" hai lần"):
        page.open_form()
        page.fill(user, "123456", "123456", email)
    with step("Bấm Tạo tài khoản"):
        page.submit()
    message = rejected_without_account(app, page, user, email)
    note = "; NHẬN XÉT: form hiện mã lỗi thô của API thay vì câu hướng dẫn đặt mật khẩu" if "VALIDATION_" in message else ""
    actual(f"Bị chặn, không tạo tài khoản. Thông báo: \"{message}\"{note}")


@case("TC-AUTH-04", "Trùng tên đăng nhập bị từ chối", "Khách", FEATURE)
def test_register_duplicate_username(driver, app):
    _, email = new_identity()
    page = RegisterPage(driver, app.web)
    expect("Báo tên đăng nhập đã tồn tại, không tạo tài khoản mới")
    with step("Mở tab Đăng ký, nhập tên đăng nhập đã có \"reader04\" với email mới"):
        page.open_form()
        page.fill("reader04", NEW_ACCOUNT_PASSWORD, NEW_ACCOUNT_PASSWORD, email)
    with step("Bấm Tạo tài khoản"):
        page.submit()
    time.sleep(2)
    assert "Xác nhận email" not in page.body(), "form vẫn chuyển sang bước xác nhận email"
    message = page.form_errors()
    assert message, "không có thông báo lỗi"
    assert app.sql("SELECT count(*) FROM users WHERE email = %s", (email,))[0][0] == 0
    assert app.sql("SELECT count(*) FROM users WHERE username = 'reader04'")[0][0] == 1
    actual(f"Bị chặn: \"{message}\"; DB vẫn chỉ có 1 tài khoản reader04")


@case("TC-AUTH-06", "Đăng nhập thành công", "Độc giả", FEATURE)
def test_login_success(driver, app):
    page = LoginPage(driver, app.web)
    expect("Vào trang chủ với vai trò READER; refresh token nằm trong cookie HttpOnly")
    with step(f"Mở /dang-nhap, nhập {READER} và mật khẩu demo, bấm Đăng nhập"):
        page.login(READER, app.password)
    with step("Chờ chuyển về trang chủ"):
        page.wait_path("/")
        page.wait(lambda d: page.role() == "READER", 15, "vai trò READER")
    cookies = [c["name"] for c in driver.get_cookies() if c.get("httpOnly")]
    assert cookies, "không thấy cookie HttpOnly nào"
    actual(f"Vào trang chủ, vai trò READER, tài khoản \"{Header(driver, app.web).account_label()}\"; cookie HttpOnly: {', '.join(cookies)}")


@case("TC-AUTH-07", "Sai mật khẩu bị từ chối", "Khách", FEATURE)
def test_login_wrong_password(driver, app):
    page = LoginPage(driver, app.web)
    expect("Báo sai thông tin đăng nhập, vẫn ở trang đăng nhập")
    with step(f"Nhập {READER} với mật khẩu sai, bấm Đăng nhập"):
        page.login(READER, "SaiMatKhau#2026")
    message = page.alert_text()
    assert message == "Email, tên đăng nhập hoặc mật khẩu không đúng.", message
    assert page.path() == "/dang-nhap"
    actual(f"Hiện \"{message}\", vẫn ở /dang-nhap")


@case("UI-LOGOUT", "Đăng xuất (bổ sung, SRS không có mã riêng)", "Độc giả", FEATURE)
def test_logout(driver, app, login):
    header = Header(driver, app.web)
    expect("Phiên kết thúc; trang cần đăng nhập chuyển về /dang-nhap")
    with step(f"Đăng nhập {READER}"):
        login(driver, READER)
    with step("Bấm ảnh đại diện, chọn Đăng xuất"):
        header.logout()
        header.wait(lambda d: header.signed_out(), 15, "trạng thái khách")
    with step("Mở lại /lich-su"):
        BasePage(driver, app.web).open("/lich-su")
        header.wait_path("/dang-nhap")
    actual("Đăng xuất xong, thanh điều hướng về trạng thái khách; /lich-su chuyển về /dang-nhap")
