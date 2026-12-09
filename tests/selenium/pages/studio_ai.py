"""Author IDE AI screens: writing assistant (AI draft accept/reject), Story Brain memory panel, story bible, manuscript import."""

import re
from typing import List

from selenium.webdriver.common.by import By

from .base import BasePage

AI_PANEL = "#studio-ai-panel"
MEMORY = "[role=dialog]"


class StudioIdePage(BasePage):
    def open_chapter(self, novel_id: str, chapter_id: str) -> None:
        self.open(f"/sang-tac/viet?novelId={novel_id}&chapterId={chapter_id}")
        self.element("[data-testid='btn-story-brain']", what="thanh công cụ IDE")

    # writing assistant ------------------------------------------------------------------------------------------------
    def open_assistant(self) -> None:
        self.element("button[aria-label='Trợ lý viết']", what="nút Trợ lý viết").click()
        self.element(AI_PANEL, what="khung Trợ lý sáng tác AI")

    def quick_continue(self) -> None:
        button = self.wait(lambda d: next((b for b in d.find_elements(By.CSS_SELECTOR, f"{AI_PANEL} button")
                                           if b.text.strip().endswith("Viết tiếp") and b.is_enabled()), False), 10, "tác vụ Viết tiếp")
        button.click()

    def wait_suggestion(self, timeout: float = 60) -> str:
        self.wait(lambda d: "gợi ý từ ai copilot" in self.element(AI_PANEL).text.lower()
                  and any(b.text.strip() == "Chấp nhận bản thảo" and b.is_enabled() for b in d.find_elements(By.CSS_SELECTOR, f"{AI_PANEL} button")),
                  timeout, "bản nháp AI sẵn sàng để chấp nhận")
        return self.element(f"{AI_PANEL} p.font-serif").text.strip()

    def accept_draft(self) -> None:
        self.click("Chấp nhận bản thảo", AI_PANEL, exact=True)

    def reject_draft(self) -> None:
        self.click("Từ chối / Bỏ qua", AI_PANEL, exact=True)

    def panel_text(self) -> str:
        return self.element(AI_PANEL).text

    # Story Brain memory panel -----------------------------------------------------------------------------------------
    def open_memory(self) -> None:
        self.element("[data-testid='btn-story-brain']", what="nút Bộ nhớ cốt truyện").click()
        self.wait(lambda d: "Bộ nhớ cốt truyện" in self.element(MEMORY).text, 15, "bảng Bộ nhớ cốt truyện")

    def pending_label(self) -> str:
        return self.driver.execute_script(
            "const b=[...document.querySelectorAll('[role=dialog] button')].find(x=>(x.getAttribute('aria-label')||'').startsWith('Chờ duyệt'));"
            "return b?b.getAttribute('aria-label'):''")

    def pending_proposals(self) -> int:
        found = re.search(r"(\d+) đề xuất", self.pending_label() or "")
        return int(found.group(1)) if found else -1

    def reanalyse(self) -> None:
        button = self.button("Phân tích lại chương đang mở", MEMORY, exact=True)
        self.scroll_to(button)
        button.click()

    def group_accept_buttons(self, enabled_only: bool = True) -> List:
        return [b for b in self.driver.find_elements(By.CSS_SELECTOR, "[data-testid^='btn-accept-group-']")
                if b.is_displayed() and (b.is_enabled() or not enabled_only)]

    def reject_stale_group(self, reason: str) -> bool:
        """Rejects one group that can no longer be approved ('Loại toàn bộ nhóm'), confirming with a reason if asked."""
        button = next((b for b in self.driver.find_elements(By.CSS_SELECTOR, f"{MEMORY} button")
                       if b.is_displayed() and b.is_enabled() and b.text.strip() == "Loại toàn bộ nhóm"), None)
        if button is None:
            return False
        self.scroll_to(button)
        button.click()
        modal = [m for m in self.driver.find_elements(By.CSS_SELECTOR, "[data-testid='modal-confirm-reject-group']") if m.is_displayed()]
        reason_box = [e for e in self.driver.find_elements(By.CSS_SELECTOR, "[data-testid='input-reject-group-reason']") if e.is_displayed()]
        if reason_box:
            reason_box[0].send_keys(reason)
        confirm = self.wait(lambda d: next((b for b in d.find_elements(By.CSS_SELECTOR, "[data-testid='btn-confirm-reject-group']")
                                            if b.is_displayed() and b.is_enabled()), None) or (not modal and True), 10, "xác nhận loại nhóm")
        if confirm is not True:
            confirm.click()
        return True

    def proposal_reject_buttons(self) -> List:
        return [b for b in self.driver.find_elements(By.CSS_SELECTOR, "[data-testid^='btn-reject-proposal-']") if b.is_displayed()]

    def memory_text(self) -> str:
        return self.element(MEMORY).text

    # story bible ------------------------------------------------------------------------------------------------------
    def open_bible(self) -> str:
        self.element("button[aria-label='Cẩm nang']", what="nút Cẩm nang").click()
        self.wait(lambda d: "Cẩm Nang Thế Giới" in self.body(), 15, "hộp thoại Cẩm Nang Thế Giới")
        return self.element(".sc-story-bible-dialog, [role=dialog]").text


class ManuscriptImportPage(BasePage):
    def open_for(self, novel_id: str) -> None:
        self.open(f"/sang-tac/tac-pham/{novel_id}/nhap-ban-thao")
        self.wait_text("1. Tải bản thảo")

    def upload(self, path: str) -> None:
        self.driver.find_element(By.CSS_SELECTOR, "input[type=file]").send_keys(path)
        self.wait(lambda d: re.search(r"(\d+) chương được phát hiện", self.body()), 20, "danh sách chương được tách")

    def detected(self) -> int:
        found = re.search(r"(\d+) chương được phát hiện", self.body())
        return int(found.group(1)) if found else -1

    def confirm(self) -> None:
        button = self.wait(lambda d: next((b for b in d.find_elements(By.CSS_SELECTOR, "button")
                                           if "Xác nhận nhập" in b.text and b.is_enabled()), False), 10, "nút Xác nhận nhập")
        self.scroll_to(button)
        button.click()

    def result_line(self, timeout: float = 90) -> str:
        found = self.wait(lambda d: re.search(r"Kết quả nhập: \d+/\d+ chương hoàn tất", self.body()), timeout, "kết quả nhập")
        return found.group(0)
