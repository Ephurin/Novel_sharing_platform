"""Reader-facing screens: search results, catalog, novel, chapter (comments, report, unlock, settings), wallet, history, author."""

import re
from typing import List

from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys

from .base import BasePage

COMMENTS = "section[aria-label='Bình luận chương']"


class SearchResultsPage(BasePage):
    PATH = "/tim-kiem"

    def titles(self) -> List[str]:
        """Novel titles of the result cards (each card has a 'Xem truyện' link)."""
        cards = self.driver.execute_script(
            "return [...document.querySelectorAll('a')].filter(a=>a.innerText.trim().startsWith('Xem truyện'))"
            ".map(a=>{let c=a;for(let i=0;i<8&&c&&!c.innerText.includes('Tác giả');i++)c=c.parentElement;return c?c.innerText:''})")
        titles = []
        for card in cards:
            found = re.search(r"^(.+ - Sample Story)$", card, re.M)
            titles.append(found.group(1) if found else card.strip().splitlines()[0])
        return titles


class CatalogPage(BasePage):
    PATH = "/danh-sach"

    def count(self) -> int:
        found = re.search(r"DANH SÁCH TRUYỆN \((\d+)\)", self.body())
        return int(found.group(1)) if found else -1

    def choose_genre(self, genre: str) -> None:
        self.click("Thể loại", exact=False)
        option = self.wait(lambda d: next((e for e in d.find_elements(By.CSS_SELECTOR, "label, [role=option], [role=menuitemcheckbox], button, input[type=checkbox] + *")
                                          if e.is_displayed() and e.text.strip() == genre), False), 10, f"lựa chọn thể loại {genre}")
        option.click()


class NovelPage(BasePage):
    def comment_box_visible(self) -> bool:
        return self.exists(".sc-comment-composer")


class ChapterPage(BasePage):
    PROSE = ".chapter-prose"

    def prose(self, timeout: float = 15) -> str:
        element = self.element(self.PROSE, timeout, "nội dung chương")
        self.wait(lambda d: len(element.text) > 200, 10, "nội dung chương đã tải")
        return element.text

    def has_prose(self) -> bool:
        return bool(self.driver.find_elements(By.CSS_SELECTOR, self.PROSE))

    # comments
    def comments_text(self) -> str:
        return self.element(COMMENTS, what="phần Bình luận chương").text

    def post_comment(self, text: str) -> None:
        editor = self.element(f"{COMMENTS} .sc-comment-composer [contenteditable='true']", what="ô viết bình luận")
        self.scroll_to(editor)
        editor.click()
        editor.send_keys(text)
        self.click("Gửi bình luận", COMMENTS, exact=True)

    def scroll_to_comment(self, text: str) -> None:
        self.driver.execute_script(
            "const t=arguments[0];const el=[...document.querySelectorAll(arguments[1]+' p,'+arguments[1]+' div')]"
            ".filter(e=>e.innerText.includes(t)&&!e.closest('.sc-comment-composer')).pop();el&&el.scrollIntoView({block:'center'})",
            text, COMMENTS)

    # report / unlock
    def report(self) -> None:
        self.element("button[aria-label='Báo cáo chương']", what="nút Báo cáo chương").click()

    def unlock_button(self):
        return self.element("[data-testid='btn-unlock-chapter']", what="nút Mở khóa")

    # reading settings
    def open_settings(self) -> None:
        self.element("button[aria-label='Tùy chỉnh đọc']", what="nút Tùy chỉnh đọc").click()
        self.element(".sc-reader-tool-panel .mantine-NumberInput-root", what="bảng Tùy chỉnh đọc")

    def set_number(self, label: str, value: str) -> None:
        field = self.driver.execute_script(
            "const root=[...document.querySelectorAll('.sc-reader-tool-panel .mantine-NumberInput-root')]"
            ".find(r=>r.innerText.includes(arguments[0])||(r.querySelector('label')||{}).innerText===arguments[0]);"
            "return root?root.querySelector('input'):null", label)
        assert field is not None, f"không thấy ô {label}"
        field.send_keys(Keys.CONTROL, "a")
        field.send_keys(value)
        field.send_keys(Keys.TAB)

    def set_background(self, value: str) -> None:
        self.element(f".sc-reader-tool-panel button[data-reader-background='{value}']", what=f"nền {value}").click()

    def settings_saved(self) -> bool:
        return "Đã lưu tùy chỉnh" in self.driver.execute_script(
            "return (document.querySelector('.sc-reader-tool-panel .sc-reader-preference-status')||{}).innerText||''")

    def reading_style(self) -> dict:
        """Font size of the reading surface and the workspace theme (data-reader-background + its --reader-page colour)."""
        return self.driver.execute_script(
            "const p=document.querySelector('.chapter-prose');const s=p&&p.closest('article');"
            "const w=document.querySelector('.sc-reader-workspace');if(!p||!s||!w)return null;"
            "return {fontSize:getComputedStyle(s).fontSize,background:w.dataset.readerBackground||'',"
            "page:getComputedStyle(w).getPropertyValue('--reader-page').trim()}")


class WalletPage(BasePage):
    PATH = "/vi"
    DIALOG = "[role='dialog']"

    def balance(self) -> int:
        self.wait(lambda d: re.search(r"Trong ví\s*\n\s*([\d.]+)", self.body()), 15, "số dư ví")
        return int(re.search(r"Trong ví\s*\n\s*([\d.]+)", self.body()).group(1).replace(".", ""))

    def open_top_up(self) -> List[str]:
        self.click("Nạp xu thử nghiệm")
        dialog = self.element(self.DIALOG, what="hộp thoại nạp xu")
        return [b.text.strip() for b in dialog.find_elements(By.CSS_SELECTOR, "button[aria-pressed]")]

    def top_up(self, package: str) -> None:
        dialog = self.element(self.DIALOG)
        next(b for b in dialog.find_elements(By.CSS_SELECTOR, "button[aria-pressed]") if b.text.strip() == package).click()
        self.click("Xác nhận nạp", self.DIALOG, exact=True)
        self.wait(lambda d: not self.exists(self.DIALOG), 15, "hộp thoại nạp xu đóng lại")


class HistoryPage(BasePage):
    PATH = "/lich-su"


class AuthorProfilePage(BasePage):
    FOLLOW = "[...document.querySelectorAll('button[aria-pressed]')].find(b=>b.innerText.trim().endsWith(arguments[0])&&!b.disabled)"

    def follow_button(self, label: str):
        return self.wait(lambda d: d.execute_script("return " + self.FOLLOW, label), 15, f'nút "{label}"')

    def followers(self) -> int:
        found = re.search(r"Người theo dõi\s*\n\s*([\d.]+)", self.body())
        return int(found.group(1).replace(".", "")) if found else -1
