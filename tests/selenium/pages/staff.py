"""Author Studio and admin screens (novel list, moderation queue, review detail)."""

import time
from typing import List

from selenium.webdriver.common.by import By

from .base import BasePage


class StudioPage(BasePage):
    PATH = "/sang-tac"
    MODAL = ".sc-animated-modal"

    def open_create(self) -> None:
        self.click("Tạo tác phẩm mới")
        self.element(f"{self.MODAL} input[placeholder='Tên tác phẩm']", what="hộp thoại Tạo tác phẩm mới")

    def fill_create(self, title: str, synopsis: str) -> None:
        modal = self.element(self.MODAL)
        self.type_into(modal.find_element(By.CSS_SELECTOR, "input[placeholder='Tên tác phẩm']"), title)
        self.type_into(modal.find_element(By.CSS_SELECTOR, "textarea"), synopsis)

    def submit_create(self) -> None:
        self.click("Tạo tác phẩm", self.MODAL, exact=True)

    def modal_open(self) -> bool:
        return self.exists(self.MODAL)

    def modal_text(self) -> str:
        return self.element(self.MODAL).text

    def filter_count(self, label: str) -> int:
        """Number in a status filter button such as 'Bản nháp (1)'."""
        button = self.button(label)
        digits = "".join(ch for ch in button.text.split("(")[-1] if ch.isdigit())
        return int(digits) if digits else -1


class AdminNovelsPage(BasePage):
    PATH = "/quan-tri/tac-pham"


class ModerationQueuePage(BasePage):
    PATH = "/quan-tri/kiem-duyet"

    def rows(self) -> List[str]:
        return [r.text for r in self.driver.find_elements(By.CSS_SELECTOR, "tbody tr") if r.is_displayed()]

    def open_row(self, contains: str) -> None:
        row = self.wait(lambda d: next((r for r in d.find_elements(By.CSS_SELECTOR, "tbody tr") if contains in r.text), False), 15,
                        f"dòng có '{contains}' trong hàng đợi")
        link = [e for e in row.find_elements(By.CSS_SELECTOR, "a, button") if "Chi tiết" in e.text]
        self.scroll_to(link[0] if link else row)
        (link[0] if link else row).click()


class ReviewDetailPage(BasePage):
    def approve(self, reason: str) -> None:
        button = self.element("[data-testid='admin-approve-review-btn']", what="nút Chấp nhận")
        for box in self.driver.find_elements(By.CSS_SELECTOR, "main input[type='text'], main textarea"):
            if box.is_displayed() and not box.get_attribute("value"):
                box.send_keys(reason)
        self.scroll_to(button)
        button.click()
        for _ in range(12):  # an optional confirmation dialog
            confirm = [b for b in self.driver.find_elements(By.CSS_SELECTOR, "[role='dialog'] button")
                       if b.is_displayed() and any(word in b.text for word in ("Xác nhận", "Chấp nhận", "Duyệt"))]
            if confirm:
                confirm[0].click()
                break
            if "Chờ xử lý" not in self.body():
                break
            time.sleep(0.25)
