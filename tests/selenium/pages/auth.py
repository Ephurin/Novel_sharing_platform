"""Login, registration (with the 8-digit email code) and the shell header (search, account menu)."""

import re
import time
from typing import Optional

import httpx
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys

from .base import BasePage


class LoginPage(BasePage):
    PATH = "/dang-nhap"
    USER = "input[autocomplete='username']"
    PASSWORD = "input[type='password']"

    def login(self, identifier: str, password: str) -> None:
        self.open()
        self.type_into(self.element(self.USER, what="ô Email hoặc tên đăng nhập"), identifier)
        self.type_into(self.element(self.PASSWORD, what="ô Mật khẩu"), password)
        self.element("form button[type='submit']").click()

    def alert_text(self) -> str:
        return self.element(".mantine-Alert-root", what="thông báo lỗi đăng nhập").text.strip()


class RegisterPage(BasePage):
    PATH = "/dang-nhap"

    def open_form(self) -> "RegisterPage":
        self.open()
        self.click("Đăng ký", exact=True)
        self.element("form input[autocomplete='new-password']", what="form Đăng ký")
        return self

    def fill(self, username: str, password: str, confirm: str, email: str) -> None:
        form = self.element("form")
        self.type_into(form.find_element(By.CSS_SELECTOR, "input[autocomplete='username']"), username)
        secrets = form.find_elements(By.CSS_SELECTOR, "input[autocomplete='new-password']")
        self.type_into(secrets[0], password)
        self.type_into(secrets[1], confirm)
        self.type_into(form.find_element(By.CSS_SELECTOR, "input[type='email']"), email)

    def submit(self) -> None:
        self.click("Tạo tài khoản", "form", exact=True)

    def form_errors(self) -> str:
        """Visible validation errors and alerts of the auth card (always-on field hints are not counted)."""
        return self.driver.execute_script(
            "return [...document.querySelectorAll('form .mantine-InputWrapper-error, form [role=alert], .mantine-Alert-root, [aria-invalid=true] ~ [id$=-error]')]"
            ".filter(e=>e.offsetParent!==null).map(e=>e.innerText.trim()).filter(Boolean).join(' | ')")

    def wait_verify_screen(self, email: str) -> None:
        self.wait_text("Xác nhận email")
        self.wait_text(email)

    def use_code(self, code: str) -> None:
        self.click("Dùng mã 8 số", exact=True)
        box = self.element("input[autocomplete='one-time-code']", what="ô mã 8 số")
        self.type_into(box, code)
        self.click("Xác nhận bằng mã", exact=True)


class Mailpit:
    """Reads the local test inbox (docker compose --profile dev-mail); nothing leaves the machine."""

    def __init__(self, url: str):
        self.url = url.rstrip("/")

    def code_for(self, email: str, timeout: float = 20) -> str:
        deadline = time.time() + timeout
        while time.time() < deadline:
            found = httpx.get(f"{self.url}/api/v1/search", params={"query": f"to:{email}"}, timeout=5).json().get("messages", [])
            if found:
                text = httpx.get(f"{self.url}/api/v1/message/{found[0]['ID']}", timeout=5).json().get("Text", "")
                match = re.search(r"\b(\d{8})\b", text)
                if match:
                    return match.group(1)
            time.sleep(0.5)
        raise AssertionError(f"Không thấy email chứa mã 8 số gửi tới {email} trong Mailpit")


class Header(BasePage):
    SEARCH = "[data-testid='navbar-global-search-input']"

    def search(self, query: str, submit: bool = True) -> None:
        box = self.element(self.SEARCH, what="ô tìm kiếm trên thanh điều hướng")
        box.click()
        box.send_keys(query)
        if submit:
            box.send_keys(Keys.ENTER)

    def suggestions(self) -> str:
        return self.element(".sc-global-search-dropdown", what="khung gợi ý tìm kiếm").text

    def logout(self) -> None:
        self.element("[data-testid='shell-avatar-btn']", what="nút tài khoản").click()
        self.element("[data-testid='shell-logout-btn']", what="nút Đăng xuất").click()

    def signed_out(self) -> bool:
        return self.role() == "" and not self.exists("[data-testid='shell-avatar-btn']")

    def account_label(self) -> Optional[str]:
        avatar = self.driver.find_elements(By.CSS_SELECTOR, "[data-testid='shell-avatar-btn']")
        return avatar[0].get_attribute("aria-label") if avatar else None
