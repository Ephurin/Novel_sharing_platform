"""
Tính năng AI trong Author IDE (chạy với --ai-stack: ai-service thật, nhà cung cấp LLM giả xác định).

Mỗi test dựng một truyện mới của tác giả reader03 trong DB tạm, đã có Story Brain đang hoạt động (bootstrap từ chương 1,
tác giả duyệt đề xuất, kích hoạt baseline), rồi thao tác hoàn toàn qua giao diện. Kết quả được đối chiếu thêm với DB tạm
để chứng minh nguyên tắc "tác giả quyết định": AI không ghi vào chương hay bộ nhớ chính thức khi tác giả chưa duyệt.
"""

import os
import tempfile
import time
import uuid

import pytest

from pages.studio_ai import ManuscriptImportPage, StudioIdePage
from support import AUTHOR, actual, case, expect, step

FEATURE = "Trợ lý AI trong Author IDE"
pytestmark = pytest.mark.ai


@pytest.fixture
def novel(app):
    if not hasattr(app.stack, "ai_url"):
        pytest.skip("cần --ai-stack (ai-service)")
    from ai_robustness import prepare_active_novel
    return prepare_active_novel(app.stack, {3: "Chương 3: Ô Thản Thành\n\nDược Lão nhắc Tiêu Viêm rằng Dị Hỏa chỉ phục tùng ý chí kiên định."})


def chapter_row(app, chapter_id):
    return app.sql("SELECT content, latest_revision_id FROM chapters WHERE chapter_id = %s", (chapter_id,))[0]


def ai_revisions(app, chapter_id) -> int:
    return app.sql("SELECT count(*) FROM chapter_revisions WHERE chapter_id = %s AND source_type = 'AI_DRAFT_ACCEPT'", (chapter_id,))[0][0]


def memory_counts(app, novel_id):
    rows = app.sql("SELECT (SELECT count(*) FROM narrative.entities WHERE novel_id::text = %s), "
                   "(SELECT count(*) FROM narrative.facts WHERE novel_id::text = %s), "
                   "(SELECT count(*) FROM narrative.events WHERE novel_id::text = %s)", (novel_id, novel_id, novel_id))[0]
    return {"entities": rows[0], "facts": rows[1], "events": rows[2]}


@case("UI-AI-01", "Tạo bản nháp AI rồi chấp nhận", "Tác giả", FEATURE)
def test_ai_draft_accept(driver, app, login, novel):
    ide = StudioIdePage(driver, app.web)
    ch = novel["chapters"][2]
    expect("Bản nháp AI chỉ vào chương khi tác giả bấm Chấp nhận; chương có revision AI_DRAFT_ACCEPT chứa đoạn AI")
    with step(f"Đăng nhập {AUTHOR}, mở Chương 2 trong IDE"):
        login(driver, AUTHOR)
        ide.open_chapter(novel["novel_id"], ch["chapter_id"])
    with step("Mở Trợ lý viết, bấm tác vụ Viết tiếp, chờ bản nháp"):
        ide.open_assistant()
        ide.quick_continue()
        suggestion = ide.wait_suggestion()
    assert ai_revisions(app, ch["chapter_id"]) == 0, "đã có revision AI trước khi chấp nhận"
    with step("Bấm Chấp nhận bản thảo"):
        ide.accept_draft()
        ide.wait(lambda d: ai_revisions(app, ch["chapter_id"]) == 1, 30, "revision AI_DRAFT_ACCEPT trong DB")
    revision = app.sql("SELECT r.content, c.latest_revision_id = r.revision_id FROM chapter_revisions r JOIN chapters c ON c.chapter_id = r.chapter_id "
                       "WHERE r.chapter_id = %s AND r.source_type = 'AI_DRAFT_ACCEPT'", (ch["chapter_id"],))[0]
    squash = lambda text: " ".join(text.split())  # noqa: E731
    assert squash(suggestion)[:40] in squash(revision[0]), "revision AI không chứa đoạn vừa chấp nhận"
    assert revision[1], "revision AI không phải revision mới nhất của chương"
    actual(f"Bản nháp \"{suggestion[:60]}…\"; sau khi chấp nhận: 1 revision AI_DRAFT_ACCEPT chứa đoạn AI và là revision mới nhất của chương")


@case("UI-AI-02", "Tạo bản nháp AI rồi từ chối", "Tác giả", FEATURE)
def test_ai_draft_reject(driver, app, login, novel):
    ide = StudioIdePage(driver, app.web)
    ch = novel["chapters"][2]
    expect("Từ chối thì chương và revision đứng nguyên, không có revision AI")
    with step(f"Đăng nhập {AUTHOR}, mở Chương 2, nhờ AI Viết tiếp"):
        login(driver, AUTHOR)
        before = chapter_row(app, ch["chapter_id"])
        ide.open_chapter(novel["novel_id"], ch["chapter_id"])
        ide.open_assistant()
        ide.quick_continue()
        ide.wait_suggestion()
    with step("Bấm Từ chối / Bỏ qua"):
        ide.reject_draft()
        ide.wait(lambda d: "Chấp nhận bản thảo" not in ide.panel_text(), 15, "bản nháp biến khỏi khung trợ lý")
        time.sleep(1.5)
    after = chapter_row(app, ch["chapter_id"])
    assert after == before, "chương hoặc revision đã thay đổi"
    assert ai_revisions(app, ch["chapter_id"]) == 0
    actual("Bản nháp biến khỏi khung trợ lý; nội dung chương và revision đầu không đổi; 0 revision AI")


@case("UI-AI-03", "Phân tích lại chương: đề xuất chờ duyệt, bộ nhớ chưa đổi", "Tác giả", FEATURE)
def test_reanalyse_keeps_memory_until_review(driver, app, login, novel):
    ide = StudioIdePage(driver, app.web)
    ch = novel["chapters"][3]
    expect("Có đề xuất mới trong Chờ duyệt; bộ nhớ chính thức không đổi khi tác giả chưa duyệt")
    with step(f"Đăng nhập {AUTHOR}, mở Chương 3, mở Bộ nhớ cốt truyện"):
        login(driver, AUTHOR)
        ide.open_chapter(novel["novel_id"], ch["chapter_id"])
        ide.open_memory()
        before = memory_counts(app, novel["novel_id"])
    with step("Bấm Phân tích lại chương đang mở"):
        ide.reanalyse()
        ide.wait(lambda d: ide.pending_proposals() > 0, 60, "đề xuất chờ duyệt")
    assert "Bộ nhớ chỉ thay đổi sau khi bạn duyệt" in ide.memory_text()
    after = memory_counts(app, novel["novel_id"])
    assert after == before, f"bộ nhớ đổi khi chưa duyệt: {before} → {after}"
    actual(f"{ide.pending_proposals()} đề xuất chờ duyệt, thông báo \"Bộ nhớ chỉ thay đổi sau khi bạn duyệt\"; "
           f"bộ nhớ (thực thể/dữ kiện/sự kiện) giữ nguyên {before}")


@case("UI-AI-04", "Duyệt nhóm đề xuất thì bộ nhớ được cập nhật", "Tác giả", FEATURE)
def test_accept_proposal_group(driver, app, login, novel):
    ide = StudioIdePage(driver, app.web)
    ch = novel["chapters"][3]
    expect("Sau khi bấm Duyệt cả nhóm, đề xuất vào bộ nhớ và số chờ duyệt giảm")
    with step(f"Đăng nhập {AUTHOR}, mở Chương 3, Bộ nhớ cốt truyện, Phân tích lại"):
        login(driver, AUTHOR)
        ide.open_chapter(novel["novel_id"], ch["chapter_id"])
        ide.open_memory()
        ide.reanalyse()
        ide.wait(lambda d: ide.pending_proposals() > 0 and ide.group_accept_buttons(), 60, "nút Duyệt cả nhóm")
        pending, before = ide.pending_proposals(), memory_counts(app, novel["novel_id"])
    with step("Bấm Duyệt cả nhóm ở nhóm đầu tiên"):
        button = ide.group_accept_buttons()[0]
        ide.scroll_to(button)
        button.click()
        ide.wait(lambda d: ide.pending_proposals() < pending, 30, "số đề xuất chờ duyệt giảm")
        ide.wait(lambda d: memory_counts(app, novel["novel_id"]) != before, 30, "bộ nhớ thay đổi")
    after = memory_counts(app, novel["novel_id"])
    actual(f"Chờ duyệt {pending} → {ide.pending_proposals()}; bộ nhớ {before} → {after}")


@case("UI-AI-05", "Loại đề xuất thì bộ nhớ giữ nguyên", "Tác giả", FEATURE)
def test_reject_proposal(driver, app, login, novel):
    ide = StudioIdePage(driver, app.web)
    ch = novel["chapters"][3]
    expect("Loại đề xuất: số chờ duyệt giảm, bộ nhớ chính thức không đổi")
    with step(f"Đăng nhập {AUTHOR}, mở Chương 3, Bộ nhớ cốt truyện, Phân tích lại"):
        login(driver, AUTHOR)
        ide.open_chapter(novel["novel_id"], ch["chapter_id"])
        ide.open_memory()
        ide.reanalyse()
        ide.wait(lambda d: ide.pending_proposals() > 0 and ide.proposal_reject_buttons(), 60, "nút Loại đề xuất")
        pending, before = ide.pending_proposals(), memory_counts(app, novel["novel_id"])
    with step("Bấm Loại đề xuất ở đề xuất đầu tiên"):
        button = ide.proposal_reject_buttons()[0]
        ide.scroll_to(button)
        button.click()
        ide.wait(lambda d: ide.pending_proposals() < pending, 30, "số đề xuất chờ duyệt giảm")
    time.sleep(1)
    after = memory_counts(app, novel["novel_id"])
    assert after == before, f"bộ nhớ đổi sau khi loại: {before} → {after}"
    actual(f"Chờ duyệt {pending} → {ide.pending_proposals()}; bộ nhớ giữ nguyên {before}")


@case("UI-AI-06", "Cẩm nang thế giới hiện dữ liệu đã duyệt", "Tác giả", FEATURE)
def test_story_bible(driver, app, login, novel):
    ide = StudioIdePage(driver, app.web)
    expect("Cẩm nang liệt kê nhân vật đã duyệt trong Story Brain")
    with step(f"Đăng nhập {AUTHOR}, mở Chương 2, bấm Cẩm nang"):
        login(driver, AUTHOR)
        ide.open_chapter(novel["novel_id"], novel["chapters"][2]["chapter_id"])
        text = ide.open_bible()
    names = [row[0] for row in app.sql("SELECT canonical_name FROM narrative.entities WHERE novel_id::text = %s", (novel["novel_id"],))]
    shown = [n for n in names if n in text]
    assert shown, f"cẩm nang không hiện nhân vật đã duyệt {names}"
    actual(f"Cẩm Nang Thế Giới hiện {len(shown)}/{len(names)} thực thể đã duyệt: {', '.join(shown)}")


def manuscript_file(first_number: int) -> str:
    folder = tempfile.mkdtemp(prefix="selenium-import-")
    path = os.path.join(folder, "ban-thao.txt")
    body = (f"Chương {first_number}: Rời sa mạc\n\n" + "Tiêu Viêm rời sa mạc Tháp Qua Nhĩ cùng Hải Ba Đông. " * 6 +
            f"\n\nChương {first_number + 1}: Ô Thản Thành\n\n" + "Dược Lão dặn Tiêu Viêm giữ kín Dị Hỏa khi vào Ô Thản Thành. " * 6)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(body)
    return path


@case("UI-AI-07", "Nhập bản thảo vào truyện mới rồi kích hoạt Story Brain", "Tác giả", FEATURE)
def test_import_manuscript_new_novel(driver, app, login):
    if not hasattr(app.stack, "ai_url"):
        pytest.skip("cần --ai-stack (ai-service)")
    page = ManuscriptImportPage(driver, app.web)
    novel_id = str(uuid.uuid4())
    author = app.sql("SELECT user_id FROM users WHERE email = %s", (AUTHOR,))[0][0]
    app.sql("INSERT INTO novels (novel_id, author_id, title, slug, synopsis, status) VALUES (%s, %s, %s, %s, %s, 'DRAFT') RETURNING novel_id",
            (novel_id, author, f"Nhập bản thảo {novel_id[:6]}", f"nhap-ban-thao-{novel_id[:8]}", "Truyện mới để thử nhập bản thảo."))
    expect("Tách đúng 2 chương, nhập 2/2, job Story Brain chờ tác giả duyệt; chỉ khi tác giả kích hoạt thì Story Brain mới hoạt động")
    with step(f"Đăng nhập {AUTHOR}, mở Nhập bản thảo của một truyện mới"):
        login(driver, AUTHOR)
        page.open_for(novel_id)
    with step("Chọn tệp .txt có 2 chương tiếng Việt"):
        page.upload(manuscript_file(1))
        detected = page.detected()
    assert detected == 2, f"tách được {detected} chương"
    with step("Bấm Xác nhận nhập 2 chương, chờ phân tích"):
        page.confirm()
        result = page.result_line()
        page.wait_text("Chờ duyệt đề xuất", 90)
    chapters = app.sql("SELECT count(*) FROM chapters WHERE novel_id = %s", (novel_id,))[0][0]
    brain_before = app.sql("SELECT status FROM narrative.story_brains WHERE novel_id::text = %s", (novel_id,))
    assert result.endswith("2/2 chương hoàn tất") and chapters == 2, f"{result}; DB {chapters} chương"
    assert not brain_before or brain_before[0][0] != "active", f"Story Brain tự kích hoạt khi tác giả chưa duyệt: {brain_before}"
    brain = lambda: (app.sql("SELECT status FROM narrative.story_brains WHERE novel_id::text = %s", (novel_id,)) or [[None]])[0][0]  # noqa: E731

    def activate() -> str:
        page.clear_toasts()  # a toast can cover the button (seen on Edge), as it would for a user
        button = page.button("Kích hoạt Story Brain Baseline")
        page.scroll_to(button)
        button.click()
        seen: list = []

        def settled(_):
            seen.extend(t for t in page.toasts() if t not in seen)
            return brain() == "active" or any("kích hoạt" in t.lower() or "baseline" in t.lower() for t in seen)
        page.wait(settled, 30, "Story Brain active hoặc thông báo kết quả kích hoạt")
        time.sleep(1)
        return " | ".join(seen)

    banner = "Tất cả các đề xuất đối chiếu đã được duyệt" in page.body()
    import_url = driver.current_url
    with step("Bấm Kích hoạt Story Brain Baseline (trang báo đã duyệt hết)"):
        first_message = activate()
    refused = brain() != "active"
    approved = stale = 0
    if refused:
        with step("Bị từ chối vì còn đề xuất chờ duyệt: mở IDE, Bộ nhớ cốt truyện, duyệt từng nhóm đề xuất"):
            ide = StudioIdePage(driver, app.web)
            first_chapter = app.sql("SELECT chapter_id FROM chapters WHERE novel_id = %s ORDER BY chapter_number LIMIT 1", (novel_id,))[0][0]
            ide.open_chapter(novel_id, str(first_chapter))
            ide.open_memory()
            stale = 0
            for _ in range(15):
                remaining = ide.pending_proposals()
                if remaining <= 0:
                    break
                buttons = ide.group_accept_buttons()
                if buttons:  # a group that is still valid: approve it
                    ide.scroll_to(buttons[0])
                    buttons[0].click()
                    approved += 1
                elif ide.reject_stale_group("Nhóm cũ sau khi bộ nhớ thay đổi (Selenium)"):  # outdated group: the UI asks to reject it
                    stale += 1
                else:
                    break
                ide.wait(lambda d: ide.pending_proposals() < remaining, 30, "số đề xuất chờ duyệt giảm")
            assert brain() != "active", "Story Brain tự kích hoạt khi tác giả mới duyệt đề xuất"
        with step("Quay lại trang Nhập bản thảo (trang giữ job trong URL ?jobId=…&step=3), bấm Kích hoạt lần nữa"):
            driver.get(import_url)
            page.wait_text("Kích hoạt Story Brain Baseline", 30)
            second_message = activate()
        assert brain() == "active", (f"Kích hoạt sau khi duyệt {approved} nhóm, loại {stale} nhóm vẫn không thành công: "
                                     f"Story Brain {brain()}; thông báo: {second_message[:300]}")
    actual(f"\"{result}\"; DB 2 chương; Story Brain trước khi kích hoạt: {brain_before[0][0] if brain_before else 'chưa có'}. "
           + (f"Trang báo \"đã duyệt hết\" ({'có' if banner else 'không'}) nhưng lần kích hoạt đầu bị từ chối: \"{first_message[:160]}\"; "
              f"tác giả duyệt {approved} nhóm và loại {stale} nhóm đã cũ trong IDE rồi kích hoạt lại → active" if refused
              else "kích hoạt ngay → active"))


@case("UI-AI-08", "Nhập bản thảo nối tiếp vào truyện đã có Story Brain", "Tác giả", FEATURE)
def test_import_manuscript_into_active_novel(driver, app, login, novel):
    page = ManuscriptImportPage(driver, app.web)
    expect("Giao diện đề nghị \"Nối tiếp: Chương 4–5\": nhập đủ 2 chương, hoặc chặn từ đầu mà không tạo chương nào")
    with step(f"Đăng nhập {AUTHOR}, mở Nhập bản thảo của truyện đã có Story Brain (3 chương)"):
        login(driver, AUTHOR)
        page.open_for(novel["novel_id"])
    with step("Chọn tệp .txt có Chương 4 và Chương 5, bấm Xác nhận nhập"):
        page.upload(manuscript_file(4))
        page.confirm()
        result = page.result_line()
    created = app.sql("SELECT chapter_number FROM chapters WHERE novel_id = %s AND chapter_number > 3 ORDER BY 1", (novel["novel_id"],))
    created = [row[0] for row in created]
    error = next((line for line in page.body().splitlines() if "Cannot create" in line or "Lỗi khi" in line), "")
    assert result.endswith("2/2 chương hoàn tất") or not created, \
        f"Nhập dở dang: \"{result}\", DB đã tạo chương {created}; thông báo: \"{error[:160]}\""
    actual(f"\"{result}\"; chương mới trong DB: {created}")
