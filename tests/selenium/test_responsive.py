"""Giao diện trên màn hình điện thoại (giả lập 390×844)."""

from pages.base import BasePage
from pages.reader import ChapterPage
from support import NOVEL_TITLE, actual, case, expect, step

FEATURE = "Giao diện điện thoại"
OVERFLOW = "return document.documentElement.scrollWidth - window.innerWidth"


@case("UI-MOBILE", "Trang chủ, trang truyện, trang đọc vừa màn hình điện thoại (bổ sung)", "Khách", FEATURE)
def test_mobile_layout(mobile_driver, app):
    page, chapter = BasePage(mobile_driver, app.web), ChapterPage(mobile_driver, app.web)
    expect("Không tràn ngang ở cả 3 trang; nội dung đọc được")
    overflow = {}
    with step("Mở trang chủ trên khung điện thoại giả lập (390×844, có cảm ứng)"):
        page.open("/")
        page.wait_text("StoryCraft")
        width = mobile_driver.execute_script("return window.innerWidth")
        assert width <= 430, f"khung hiển thị không phải cỡ điện thoại: {width}px"
        overflow["trang chủ"] = mobile_driver.execute_script(OVERFLOW)
    with step("Mở trang truyện Ashenhold"):
        page.open(app.fixture["novel"])
        page.wait_text(NOVEL_TITLE)
        overflow["trang truyện"] = mobile_driver.execute_script(OVERFLOW)
    with step("Mở Chương 1"):
        chapter.open(app.fixture["chapter1"])
        text = chapter.prose()
        overflow["trang đọc"] = mobile_driver.execute_script(OVERFLOW)
    assert all(value <= 1 for value in overflow.values()), f"tràn ngang (px): {overflow}"
    actual(f"Khung {width}px; độ tràn ngang (px): {overflow}; chương 1 hiện {len(text)} ký tự")
