"""Ví xu (cổng thanh toán giả lập): gói nạp, nạp xu, mở khoá chương VIP, không đủ xu."""

from pages.reader import ChapterPage, WalletPage
from support import LOW_BALANCE_READER, READER, READER_B, actual, case, expect, step

FEATURE = "Ví và thanh toán"


@case("TC-PAY-01", "Hiển thị các gói nạp", "Độc giả", FEATURE)
def test_top_up_packages(driver, app, login):
    wallet = WalletPage(driver, app.web)
    expect("Hiện đủ 4 gói nạp")
    with step(f"Đăng nhập {READER}, mở Ví xu"):
        login(driver, READER)
        wallet.open()
        balance = wallet.balance()
    with step("Bấm Nạp xu thử nghiệm"):
        packages = wallet.open_top_up()
    assert packages == ["100 xu", "500 xu", "1.000 xu", "5.000 xu"], packages
    actual(f"Số dư {balance} xu; hộp thoại có 4 gói: {', '.join(packages)}")


@case("TC-PAY-02", "Nạp gói 500 xu thành công", "Độc giả", FEATURE)
def test_top_up_500(driver, app, login):
    wallet = WalletPage(driver, app.web)
    expect("Số dư tăng 500 xu, lịch sử có giao dịch nạp")
    with step(f"Đăng nhập {READER}, mở Ví xu, ghi lại số dư"):
        login(driver, READER)
        wallet.open()
        before = wallet.balance()
    with step("Bấm Nạp xu thử nghiệm, chọn 500 xu, bấm Xác nhận nạp"):
        wallet.open_top_up()
        wallet.top_up("500 xu")
    with step("Tải lại Ví xu, xem số dư và lịch sử giao dịch"):
        wallet.open()
        wallet.wait(lambda d: wallet.balance() == before + 500, 15, f"số dư {before + 500}")
        wallet.wait_text("Nạp xu vào ví")
    actual(f"Số dư {before} → {wallet.balance()} xu (+500); lịch sử có dòng \"Nạp xu vào ví\"")


@case("TC-PAY-04", "Mở khoá chương VIP bằng xu", "Độc giả", FEATURE)
def test_unlock_vip(driver, app, login):
    wallet, chapter = WalletPage(driver, app.web), ChapterPage(driver, app.web)
    price = int(app.fixture["vip_price"])
    expect(f"Trừ {price} xu và đọc được nội dung VIP")
    with step(f"Đăng nhập {READER_B}, ghi lại số dư"):
        login(driver, READER_B)
        wallet.open()
        before = wallet.balance()
    with step(f"Mở Chương {app.fixture['vip_number']} (VIP), bấm Mở khóa · {price} xu"):
        chapter.open(app.fixture["vip"])
        chapter.wait_text("Chương VIP đang khóa")
        chapter.unlock_button().click()
        length = len(chapter.prose())
    with step("Kiểm tra số dư ví"):
        wallet.open()
        wallet.wait(lambda d: wallet.balance() == before - price, 15, f"số dư {before - price}")
    with step("Mở lại chương VIP"):
        chapter.open(app.fixture["vip"])
        chapter.prose()
    actual(f"Đọc được chương VIP ({length} ký tự); số dư {before} → {before - price} xu; mở lại vẫn đọc được")


@case("TC-PAY-05", "Không đủ xu thì không mở khoá được", "Độc giả", FEATURE)
def test_unlock_without_enough_coins(driver, app, login):
    wallet, chapter = WalletPage(driver, app.web), ChapterPage(driver, app.web)
    price = int(app.fixture["vip_price"])
    expect("Nút mở khoá bị tắt, báo số xu còn thiếu, không trừ xu")
    with step(f"Đăng nhập {LOW_BALANCE_READER}, ghi lại số dư"):
        login(driver, LOW_BALANCE_READER)
        wallet.open()
        before = wallet.balance()
    assert before < price, f"tiền điều kiện sai: số dư {before} không nhỏ hơn giá {price}"
    with step(f"Mở Chương {app.fixture['vip_number']} (VIP)"):
        chapter.open(app.fixture["vip"])
        chapter.wait_text(f"bạn còn thiếu {price - before} xu")
    disabled = not chapter.unlock_button().is_enabled()
    assert disabled, "nút Mở khóa vẫn bấm được"
    assert not chapter.has_prose()
    with step("Kiểm tra lại số dư"):
        wallet.open()
        after = wallet.balance()
    assert after == before
    chapter.open(app.fixture["vip"])
    chapter.wait_text(f"bạn còn thiếu {price - before} xu")
    actual(f"Số dư {before} xu: hiện \"bạn còn thiếu {price - before} xu\", nút Mở khóa bị tắt, số dư giữ nguyên {after} xu")
