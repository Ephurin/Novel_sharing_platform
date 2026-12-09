"""Tìm kiếm, lọc, đọc chương, chương VIP với khách, lịch sử đọc, tùy chỉnh đọc."""

import time

from pages.auth import Header
from pages.reader import CatalogPage, ChapterPage, HistoryPage, SearchResultsPage
from support import NOVEL_TITLE, OTHER_TITLE, READER_B, actual, case, expect, step

FEATURE = "Đọc và tìm kiếm"
NO_RESULT_QUERY = "zzqxkhongcotruyen"


@case("TC-READ-05", "Tìm truyện theo từ khoá", "Khách", FEATURE)
def test_search_by_keyword(driver, app):
    header, results = Header(driver, app.web), SearchResultsPage(driver, app.web)
    expect("Gợi ý và trang kết quả đều có truyện Ashenhold")
    with step("Mở trang chủ, gõ \"Ashenhold\" vào ô tìm kiếm"):
        header.open("/")
        header.search("Ashenhold", submit=False)
        header.wait(lambda d: NOVEL_TITLE in header.suggestions(), 15, "gợi ý có Ashenhold")
    with step("Nhấn Enter để xem toàn bộ kết quả"):
        header.element(Header.SEARCH).send_keys("\n")
        results.wait_path_startswith("/tim-kiem")
        results.wait(lambda d: results.titles(), 15, "thẻ kết quả")
    titles = results.titles()
    assert NOVEL_TITLE in titles, titles
    actual(f"Gợi ý có \"{NOVEL_TITLE}\"; {results.path()} trả {len(titles)} kết quả: {', '.join(titles)}")


@case("TC-READ-07", "Từ khoá không có kết quả", "Khách", FEATURE)
def test_search_no_result(driver, app):
    header, results = Header(driver, app.web), SearchResultsPage(driver, app.web)
    expect("Danh sách rỗng kèm thông báo, không báo lỗi")
    with step(f"Gõ \"{NO_RESULT_QUERY}\" vào ô tìm kiếm"):
        header.open("/")
        header.search(NO_RESULT_QUERY, submit=False)
        header.wait(lambda d: "Không tìm thấy truyện phù hợp" in header.suggestions(), 15, "gợi ý báo không tìm thấy")
    with step("Nhấn Enter"):
        header.element(Header.SEARCH).send_keys("\n")
        results.wait_path_startswith("/tim-kiem")
        results.wait_text("Chưa tìm thấy truyện phù hợp")
    assert not results.titles()
    actual("Gợi ý: \"Không tìm thấy truyện phù hợp\"; trang Tìm kiếm 0 kết quả, \"Chưa tìm thấy truyện phù hợp\"")


@case("TC-READ-06", "Lọc theo thể loại, không cần từ khoá", "Khách", FEATURE)
def test_filter_by_genre(driver, app):
    catalog = CatalogPage(driver, app.web)
    expect("Chỉ còn truyện thuộc thể loại Cultivation")
    with step("Mở Danh sách truyện"):
        catalog.open()
        catalog.wait_text(NOVEL_TITLE)
        before = catalog.count()
    with step("Mở bộ lọc Thể loại, chọn Cultivation"):
        catalog.choose_genre("Cultivation")
        catalog.wait(lambda d: catalog.count() == 1 and OTHER_TITLE in catalog.body(), 15, "chỉ còn 1 truyện Cultivation")
    assert NOVEL_TITLE not in catalog.body().split("DANH SÁCH TRUYỆN")[-1]
    actual(f"Từ {before} truyện còn {catalog.count()}: \"{OTHER_TITLE}\"; URL {catalog.path()}")


@case("TC-SYS-01", "Khách đọc chương miễn phí", "Khách", FEATURE)
def test_guest_reads_free_chapter(driver, app):
    chapter = ChapterPage(driver, app.web)
    expect("Đọc được nội dung chương khi chưa đăng nhập")
    with step("Chưa đăng nhập, mở Chương 1 của Ashenhold"):
        chapter.open(app.fixture["chapter1"])
        text = chapter.prose()
    actual(f"Hiện nội dung chương 1 ({len(text)} ký tự)")


@case("TC-NOV-12", "Khách không đọc được chương VIP", "Khách", FEATURE)
def test_guest_vip_locked(driver, app):
    chapter = ChapterPage(driver, app.web)
    expect("Chương bị khoá, không lộ nội dung")
    with step(f"Chưa đăng nhập, mở Chương {app.fixture['vip_number']} (VIP, {app.fixture['vip_price']} xu)"):
        chapter.open(app.fixture["vip"])
        chapter.wait_text("Chương VIP đang khóa")
    assert not chapter.has_prose(), "trang vẫn hiện nội dung chương"
    chapter.button("Đăng nhập để mở khóa")
    actual("Hiện \"Chương VIP đang khóa\" và nút \"Đăng nhập để mở khóa\"; không có nội dung chương")


@case("TC-READ-10", "Lịch sử đọc yêu cầu đăng nhập", "Khách", FEATURE)
def test_history_requires_login(driver, app):
    page = HistoryPage(driver, app.web)
    expect("Chuyển sang trang đăng nhập")
    with step("Chưa đăng nhập, mở /lich-su"):
        page.open()
        page.wait_path("/dang-nhap")
    actual("Bị chuyển sang /dang-nhap")


@case("TC-READ-09", "Đọc chương rồi thấy trong Lịch sử đọc", "Độc giả", FEATURE)
def test_history_after_reading(driver, app, login):
    chapter, history = ChapterPage(driver, app.web), HistoryPage(driver, app.web)
    expect("Lịch sử đọc ghi đúng truyện và chương vừa đọc")
    with step(f"Đăng nhập {READER_B}, mở Chương 2"):
        login(driver, READER_B)
        chapter.open(app.fixture["chapter2"])
        chapter.prose()
    with step("Cuộn xuống cuối chương"):
        driver.execute_script("window.scrollTo(0, document.body.scrollHeight * 0.6)")
        time.sleep(2.5)
    with step("Mở Lịch sử đọc"):
        history.open()
        history.wait_text(NOVEL_TITLE)
        history.wait_text("Chương 2")
    actual("Lịch sử đọc có \"Ashenhold - Sample Story\" kèm Chương 2")


@case("TC-READ-14", "Tùy chỉnh đọc được lưu cho người dùng", "Độc giả", FEATURE)
def test_reading_settings_persist(driver, app, login):
    chapter = ChapterPage(driver, app.web)
    expect("Cỡ chữ 20 và nền Sepia vẫn còn sau khi tải lại trang")
    with step(f"Đăng nhập {READER_B}, mở Chương 1"):
        login(driver, READER_B)
        chapter.open(app.fixture["chapter1"])
        chapter.prose()
        before = chapter.reading_style()
    with step("Mở Tùy chỉnh đọc, đặt Cỡ chữ 20, chọn nền Sepia"):
        chapter.open_settings()
        chapter.set_number("Cỡ chữ", "20")
        chapter.set_background("SEPIA")
        chapter.wait(lambda d: chapter.settings_saved(), 15, "\"Đã lưu tùy chỉnh\"")
    with step("Tải lại trang"):
        driver.refresh()
        chapter.prose()
        chapter.wait(lambda d: (chapter.reading_style() or {}).get("fontSize") == "20px", 15, "cỡ chữ 20px sau khi tải lại")
    after = chapter.reading_style()
    assert after["background"] == "SEPIA" and before["background"] != "SEPIA", f"nền: {before} → {after}"
    actual(f"Trước: cỡ chữ {before['fontSize']}, nền {before['background']} ({before['page']}); "
           f"sau khi tải lại: {after['fontSize']}, nền {after['background']} ({after['page']}, Giấy ngà)")
