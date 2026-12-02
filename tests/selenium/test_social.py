"""Bình luận (sạch, dính từ khoá, admin duyệt), khách không bình luận, theo dõi tác giả."""

import uuid

from pages.reader import AuthorProfilePage, ChapterPage, NovelPage
from pages.staff import ModerationQueuePage, ReviewDetailPage
from support import ADMIN, FILTER_WORD, READER, READER_B, actual, case, expect, step

FEATURE = "Tương tác"


@case("TC-SOC-07", "Khách không bình luận được", "Khách", FEATURE)
def test_guest_cannot_comment(driver, app):
    novel = NovelPage(driver, app.web)
    expect("Không có ô viết bình luận, yêu cầu đăng nhập")
    with step("Chưa đăng nhập, mở trang truyện Ashenhold, cuộn tới Bình luận tác phẩm"):
        novel.open(app.fixture["novel"])
        novel.wait_text("Đăng nhập để bình luận.")
        driver.execute_script("[...document.querySelectorAll('p')].find(p=>p.innerText.trim()==='Đăng nhập để bình luận.')?.scrollIntoView({block:'center'})")
    assert not novel.comment_box_visible(), "khách vẫn thấy ô viết bình luận"
    actual("Phần bình luận chỉ hiện \"Đăng nhập để bình luận.\", không có ô viết bình luận")


@case("TC-SOC-01", "Độc giả bình luận nội dung sạch", "Độc giả", FEATURE)
def test_reader_clean_comment(driver, app, login):
    chapter = ChapterPage(driver, app.web)
    text = f"Chương này cuốn hút, nhịp truyện rất tốt. (Selenium {uuid.uuid4().hex[:6]})"
    expect("Bình luận được duyệt ngay và hiện công khai")
    with step(f"Đăng nhập {READER}, mở Chương 2"):
        login(driver, READER)
        chapter.open(app.fixture["chapter2"])
        chapter.prose()
    with step(f"Gõ bình luận \"{text}\", bấm Gửi bình luận"):
        chapter.post_comment(text)
        chapter.wait(lambda d: text in chapter.comments_text().split("Nhắn riêng cho tác giả")[-1], 15, "bình luận mới trong danh sách")
        chapter.scroll_to_comment(text)
    section = chapter.comments_text()
    assert "CHỜ DUYỆT" not in section, "bình luận sạch lại bị giữ chờ duyệt"
    with step("Mở lại chương với tư cách khách"):
        driver.delete_all_cookies()
        driver.execute_script("localStorage.clear();sessionStorage.clear()")
        chapter.open(app.fixture["chapter2"])
        chapter.prose()
        chapter.wait(lambda d: text in chapter.comments_text(), 15, "khách thấy bình luận")
        chapter.scroll_to_comment(text)
    actual("Bình luận hiện ngay, không có nhãn CHỜ DUYỆT; khách mở lại chương cũng thấy")


@case("TC-SOC-02", "Bình luận dính từ khoá chờ duyệt, khách không thấy", "Độc giả", FEATURE)
def test_flagged_comment_pending(driver, app, login):
    chapter = ChapterPage(driver, app.web)
    text = f"Bình luận có {FILTER_WORD} cần duyệt ({uuid.uuid4().hex[:6]})"
    expect("Bình luận gắn nhãn CHỜ DUYỆT, chỉ người viết thấy")
    with step(f"Đăng nhập {READER}, mở Chương 1, gửi bình luận chứa từ khoá bị lọc"):
        login(driver, READER)
        chapter.open(app.fixture["chapter1"])
        chapter.prose()
        chapter.post_comment(text)
        chapter.wait_text("Bình luận đang chờ kiểm duyệt. Chỉ bạn thấy nội dung này.")
        chapter.scroll_to_comment(text)
    assert "CHỜ DUYỆT" in chapter.comments_text()
    with step("Đăng xuất, mở lại chương với tư cách khách"):
        driver.delete_all_cookies()
        driver.execute_script("localStorage.clear();sessionStorage.clear()")
        chapter.open(app.fixture["chapter1"])
        chapter.prose()
        chapter.wait(lambda d: "bình luận" in chapter.comments_text(), 15, "phần bình luận")
    assert text not in chapter.comments_text(), "khách vẫn thấy bình luận đang chờ duyệt"
    actual("Người viết thấy nhãn CHỜ DUYỆT và \"Bình luận đang chờ kiểm duyệt\"; khách không thấy bình luận")


@case("TC-SOC-03", "Admin duyệt bình luận thì bình luận hiển thị công khai", "Admin", FEATURE)
def test_admin_approves_comment(driver, app, login):
    chapter, queue, detail = ChapterPage(driver, app.web), ModerationQueuePage(driver, app.web), ReviewDetailPage(driver, app.web)
    text = f"Chờ admin duyệt {FILTER_WORD} ({uuid.uuid4().hex[:6]})"
    expect("Sau khi admin chấp nhận, khách thấy bình luận")
    with step(f"Tiền điều kiện: {READER_B} gửi bình luận chứa từ khoá ở Chương 3"):
        login(driver, READER_B)
        chapter.open(app.fixture["chapter3"])
        chapter.prose()
        chapter.post_comment(text)
        chapter.wait_text("Bình luận đang chờ kiểm duyệt")
        driver.delete_all_cookies()
        driver.execute_script("localStorage.clear();sessionStorage.clear()")
    with step(f"Đăng nhập {ADMIN}, mở Kiểm duyệt, chọn dòng bình luận vừa gửi"):
        login(driver, ADMIN)
        queue.open()
        queue.open_row(text[:20])
        detail.wait_text("Chi tiết kiểm duyệt")
    with step("Bấm Chấp nhận"):
        detail.approve("Selenium: nội dung hợp lệ")
        detail.wait(lambda d: "Chờ xử lý" not in detail.body(), 15, "trạng thái hết Chờ xử lý")
    status_after = detail.body()
    with step("Đăng xuất, mở Chương 3 với tư cách khách"):
        driver.delete_all_cookies()
        driver.execute_script("localStorage.clear();sessionStorage.clear()")
        chapter.open(app.fixture["chapter3"])
        chapter.prose()
        chapter.wait(lambda d: text in chapter.comments_text(), 15, "khách thấy bình luận đã duyệt")
        chapter.scroll_to_comment(text)
    label = next((w for w in ("Đã chấp nhận", "Đã duyệt", "Chấp nhận", "APPROVED") if w in status_after), "đã xử lý")
    actual(f"Admin mở bình luận trong hàng đợi, bấm Chấp nhận (trạng thái: {label}); khách thấy bình luận ở Chương 3")


@case("TC-SOC-11", "Theo dõi và bỏ theo dõi tác giả", "Độc giả", FEATURE)
def test_follow_author(driver, app, login):
    profile = AuthorProfilePage(driver, app.web)
    expect("Nút chuyển sang Đang theo dõi, số người theo dõi tăng 1; bỏ theo dõi thì trở lại")
    with step(f"Đăng nhập {READER_B}, mở trang tác giả Reader 03"):
        login(driver, READER_B)
        profile.open(app.fixture["author"])
        button = profile.follow_button("Theo dõi")
        before = profile.followers()
    with step("Bấm Theo dõi"):
        button.click()
        profile.follow_button("Đang theo dõi")
        profile.wait(lambda d: profile.followers() == before + 1, 15, "số người theo dõi tăng")
    rows = app.sql("SELECT count(*) FROM follows f JOIN users a ON a.user_id = f.author_id JOIN users r ON r.user_id = f.follower_id "
                   "WHERE a.email = 'reader03@example.com' AND r.email = %s", (READER_B,))[0][0]
    assert rows == 1, f"DB follows = {rows}"
    shot_state = profile.followers()
    with step("Bấm Đang theo dõi để bỏ theo dõi"):
        profile.follow_button("Đang theo dõi").click()
        profile.follow_button("Theo dõi")
        profile.wait(lambda d: profile.followers() == before, 15, "số người theo dõi giảm lại")
    with step("Theo dõi lại để chụp trạng thái"):
        profile.follow_button("Theo dõi").click()
        profile.follow_button("Đang theo dõi")
    actual(f"Người theo dõi {before} → {shot_state} (DB có 1 dòng follows) → {before} sau khi bỏ; theo dõi lại để chụp ảnh")
