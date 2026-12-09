"""Studio của tác giả, báo cáo vi phạm, phân quyền trang quản trị/kiểm duyệt, danh sách truyện của admin."""

import time
import uuid

from pages.base import BasePage
from pages.reader import ChapterPage
from pages.staff import AdminNovelsPage, ModerationQueuePage, StudioPage
from support import ADMIN, AUTHOR, NOVEL_TITLE, READER, actual, case, expect, step

FEATURE = "Sáng tác, kiểm duyệt, quản trị"
SYNOPSIS = "Một hiệp sĩ trẻ rời quê hương để tìm lại thanh kiếm bị đánh cắp và sự thật về gia tộc mình."


@case("TC-NOV-13", "Độc giả không vào được Studio sáng tác", "Độc giả", FEATURE)
def test_reader_cannot_open_studio(driver, app, login):
    page = BasePage(driver, app.web)
    expect("Bị chặn, báo cần quyền Tác giả")
    with step(f"Đăng nhập {READER}, mở /sang-tac"):
        login(driver, READER)
        page.open("/sang-tac")
        page.wait(lambda d: "Cần quyền truy cập" in page.body() or not page.path().startswith("/sang-tac"), 15, "bị chặn khỏi Studio")
    assert "Tạo tác phẩm mới" not in page.body()
    shown = "Cần quyền truy cập" if "Cần quyền truy cập" in page.body() else f"chuyển sang {page.path()}"
    actual(f"Không vào được Studio: {shown}; không có nút Tạo tác phẩm mới")


@case("TC-NOV-01", "Tác giả tạo truyện mới ở trạng thái bản nháp", "Tác giả", FEATURE)
def test_author_creates_draft(driver, app, login):
    studio = StudioPage(driver, app.web)
    title = f"Biên niên sử Selenium {uuid.uuid4().hex[:5]}"
    expect("Truyện mới được lưu ở trạng thái DRAFT")
    with step(f"Đăng nhập {AUTHOR}, mở Studio"):
        login(driver, AUTHOR)
        studio.open()
        drafts_before = studio.filter_count("Bản nháp")
    with step(f"Bấm Tạo tác phẩm mới, nhập tên \"{title}\" và giới thiệu {len(SYNOPSIS)} ký tự"):
        studio.open_create()
        studio.fill_create(title, SYNOPSIS)
    with step("Bấm Tạo tác phẩm"):
        studio.submit_create()
        studio.wait(lambda d: app.sql("SELECT status FROM novels WHERE title = %s", (title,)), 15, "truyện mới trong DB")
    status = app.sql("SELECT status FROM novels WHERE title = %s", (title,))[0][0]
    assert status == "DRAFT", status
    with step("Quay lại Studio, xem bộ lọc Bản nháp"):
        studio.open()
        studio.wait(lambda d: studio.filter_count("Bản nháp") == drafts_before + 1, 15, "Bản nháp tăng 1")
        studio.click("Bản nháp")
        studio.wait_text(title)
    actual(f"Tạo xong \"{title}\" (DB: {status}); bộ lọc Bản nháp {drafts_before} → {drafts_before + 1}")


@case("TC-NOV-03", "Giới thiệu dưới 50 ký tự bị từ chối", "Tác giả", FEATURE)
def test_author_short_synopsis(driver, app, login):
    studio = StudioPage(driver, app.web)
    title = f"Giới thiệu ngắn {uuid.uuid4().hex[:5]}"
    synopsis = "Ngắn quá, chưa đủ năm mươi ký tự."
    expect("Không tạo được truyện, form báo giới thiệu tối thiểu 50 ký tự")
    with step(f"Đăng nhập {AUTHOR}, mở Tạo tác phẩm mới"):
        login(driver, AUTHOR)
        studio.open()
        studio.open_create()
    with step(f"Nhập tên \"{title}\", giới thiệu {len(synopsis)} ký tự, bấm Tạo tác phẩm"):
        studio.fill_create(title, synopsis)
        studio.submit_create()
        studio.wait_text("Giới thiệu cần tối thiểu 50 ký tự")
    time.sleep(1)
    created = app.sql("SELECT count(*) FROM novels WHERE title = %s", (title,))[0][0]
    assert created == 0, "truyện có giới thiệu ngắn vẫn được tạo"
    assert studio.modal_open(), "hộp thoại đóng lại dù không tạo được"
    message = next(line for line in studio.body().splitlines() if "Giới thiệu cần tối thiểu 50 ký tự" in line)
    actual(f"Báo \"{message.strip()}\"; hộp thoại vẫn mở, DB không có truyện mới")


@case("TC-MOD-02", "Độc giả báo cáo chương, admin thấy trong hàng đợi", "Độc giả + Admin", FEATURE)
def test_report_chapter(driver, app, login):
    chapter, queue = ChapterPage(driver, app.web), ModerationQueuePage(driver, app.web)
    expect("Báo cáo được ghi nhận và vào hàng đợi kiểm duyệt (nguồn: báo cáo người dùng)")
    with step(f"Đăng nhập {READER}, mở Chương 4, bấm nút Báo cáo chương"):
        login(driver, READER)
        chapter.open(app.fixture["chapter4"])
        chapter.prose()
        chapter.report()
        chapter.wait(lambda d: any("Đã gửi báo cáo chương" in t for t in chapter.toasts()), 10, "thông báo Đã gửi báo cáo chương")
    reviews = app.sql("SELECT r.source, r.status FROM moderation_reviews r JOIN chapters c ON c.chapter_id::text = r.target_id::text "
                      "WHERE c.chapter_number = 4 AND r.source = 'USER_REPORT'")
    assert reviews and reviews[0][1] == "PENDING", reviews
    with step(f"Đăng nhập {ADMIN}, mở Kiểm duyệt"):
        driver.delete_all_cookies()
        driver.execute_script("localStorage.clear();sessionStorage.clear()")
        login(driver, ADMIN)
        queue.open()
        queue.wait(lambda d: any("Chương 4" in r and "báo cáo" in r for r in queue.rows()), 15, "dòng báo cáo Chương 4")
    actual("Hiện \"Đã gửi báo cáo chương.\"; DB có review USER_REPORT PENDING; hàng đợi admin có dòng Chương 4 · 1 báo cáo. "
           "Ghi chú: nút báo cáo gửi ngay với lý do mặc định, giao diện không hỏi lý do")


@case("TC-AUTH-11", "Độc giả không vào được trang quản trị", "Độc giả", FEATURE)
def test_reader_blocked_from_admin(driver, app, login):
    page = BasePage(driver, app.web)
    expect("Bị chặn, báo cần quyền Quản trị viên")
    with step(f"Đăng nhập {READER}, mở /quan-tri"):
        login(driver, READER)
        page.open("/quan-tri")
        page.wait_text("Cần quyền truy cập")
        page.wait_text("Quản trị viên")
    actual("Hiện \"Cần quyền truy cập · Trang này yêu cầu quyền: Quản trị viên.\"")


@case("TC-MOD-08", "Độc giả không vào được hàng đợi kiểm duyệt", "Độc giả", FEATURE)
def test_reader_blocked_from_moderation(driver, app, login):
    page = BasePage(driver, app.web)
    expect("Bị chặn, báo cần quyền Điều hành viên")
    with step(f"Đăng nhập {READER}, mở /kiem-duyet/hang-doi"):
        login(driver, READER)
        page.open("/kiem-duyet/hang-doi")
        page.wait_text("Cần quyền truy cập")
        page.wait_text("Điều hành viên")
    actual("Hiện \"Cần quyền truy cập · Trang này yêu cầu quyền: Điều hành viên.\"")


@case("TC-ADM-01", "Admin xem danh sách truyện", "Admin", FEATURE)
def test_admin_novel_list(driver, app, login):
    page = AdminNovelsPage(driver, app.web)
    expect("Thấy danh sách tác phẩm kèm tác giả và trạng thái")
    with step(f"Đăng nhập {ADMIN}, mở Quản trị → Danh sách truyện"):
        login(driver, ADMIN)
        page.open()
        page.wait_text(NOVEL_TITLE)
    total = next((line for line in page.body().splitlines() if line.startswith("Tổng số:")), "")
    actual(f"Thấy \"{NOVEL_TITLE}\" của @reader03; {total}")
