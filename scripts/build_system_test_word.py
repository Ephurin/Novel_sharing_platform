"""
Builds the system test report (Word) from the same files as the workbook, never from hand-typed numbers:
  <evidence>/workbook-summary.json  rows, defects, unit and UI acceptance data written by build_system_test_report.py
  <evidence>/main-head/manifest.json environment, SHA, per-run counts and screenshots of the suite
  <evidence>/fail-causes.json        cause group, severity, analysis and proposal of every Fail
Charts are drawn with matplotlib into <evidence>/report-figures/. Tables are numbered "Bảng N", figures "Hình N".

Usage (repo root, test venv):
  python scripts/build_system_test_word.py --evidence docs/development/SYSTEM-TEST-<date> --out <evidence>/BAO_CAO_KIEM_THU.docx
"""

import argparse
import json
import os
from collections import Counter, OrderedDict
from typing import Any, Dict, List, Optional, Sequence

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from docx import Document  # noqa: E402
from docx.enum.section import WD_ORIENT  # noqa: E402
from docx.enum.table import WD_TABLE_ALIGNMENT  # noqa: E402
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK  # noqa: E402
from docx.oxml import OxmlElement  # noqa: E402
from docx.oxml.ns import qn  # noqa: E402
from docx.shared import Cm, Pt, RGBColor  # noqa: E402

FONT = "Times New Roman"
COLORS = {"Pass": "#4E9A5B", "Fail": "#C0504D", "N/A": "#A6A6A6"}
CAUSE_COLORS = {"Lỗi sản phẩm": "#C0504D", "Script test cũ": "#E1A93A", "Môi trường": "#5B7FB5", "Chưa triển khai": "#8C8C8C"}
SEED_ACCOUNTS = [("reader02@example.com", "ADMIN", "Duyệt nội dung, khoá tài khoản, gỡ/khôi phục truyện, duyệt rút tiền"),
                 ("reader03@example.com", "AUTHOR", "Tác giả của truyện mẫu Ashenhold (có chương miễn phí và chương VIP)"),
                 ("reader04@example.com", "READER", "Độc giả chính của các luồng đọc, bình luận, ví"),
                 ("reader05@example.com", "READER", "Độc giả thứ hai: kiểm tra phân quyền giữa người dùng, theo dõi tác giả")]


class Report:
    def __init__(self, evidence: str):
        self.evidence = evidence
        self.figures_dir = os.path.join(evidence, "report-figures")
        os.makedirs(self.figures_dir, exist_ok=True)
        self.table_no = 0
        self.figure_no = 0
        self.doc = Document()
        self._setup()

    # layout ---------------------------------------------------------------------
    def _setup(self):
        section = self.doc.sections[0]
        section.page_height, section.page_width = Cm(29.7), Cm(21.0)
        section.top_margin, section.bottom_margin = Cm(2.0), Cm(2.0)
        section.left_margin, section.right_margin = Cm(3.0), Cm(2.0)
        styles = self.doc.styles
        normal = styles["Normal"]
        normal.font.name, normal.font.size = FONT, Pt(13)
        normal.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
        normal.paragraph_format.space_after = Pt(6)
        normal.paragraph_format.line_spacing = 1.3
        for level, size in ((1, 15), (2, 13.5), (3, 13)):
            style = styles[f"Heading {level}"]
            style.font.name, style.font.size, style.font.bold = FONT, Pt(size), True
            style.font.italic = level == 3
            style.font.color.rgb = RGBColor(0, 0, 0)
            style.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
            style.paragraph_format.space_before = Pt(12 if level == 1 else 8)
            style.paragraph_format.space_after = Pt(6)
            style.paragraph_format.keep_with_next = True
        footer = section.footer.paragraphs[0]
        footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
        self._field(footer, "PAGE")

    @staticmethod
    def _field(paragraph, code: str):
        run = paragraph.add_run()
        for kind, text in (("begin", None), (None, code), ("end", None)):
            if kind:
                element = OxmlElement("w:fldChar")
                element.set(qn("w:fldCharType"), kind)
                if kind == "begin":
                    element.set(qn("w:dirty"), "true")
            else:
                element = OxmlElement("w:instrText")
                element.set(qn("xml:space"), "preserve")
                element.text = f" {text} "
            run._r.append(element)

    def heading(self, text: str, level: int = 1):
        self.doc.add_heading(text, level=level)

    def para(self, text: str, *, bold_prefix: Optional[str] = None, align=WD_ALIGN_PARAGRAPH.JUSTIFY, italic=False, size=None):
        p = self.doc.add_paragraph()
        p.alignment = align
        p.paragraph_format.first_line_indent = Cm(1.0) if align == WD_ALIGN_PARAGRAPH.JUSTIFY and not bold_prefix else None
        if bold_prefix:
            run = p.add_run(bold_prefix)
            run.bold = True
        run = p.add_run(text)
        run.italic = italic
        if size:
            run.font.size = Pt(size)
        return p

    def bullets(self, items: Sequence[str]):
        for item in items:
            p = self.doc.add_paragraph(style="List Bullet")
            p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            if ": " in item and item.index(": ") < 60:
                head, tail = item.split(": ", 1)
                p.add_run(head + ": ").bold = True
                p.add_run(tail)
            else:
                p.add_run(item)

    def next_table(self) -> int:
        self.table_no += 1
        return self.table_no

    def next_figure(self) -> int:
        self.figure_no += 1
        return self.figure_no

    def caption(self, text: str):
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.keep_with_next = text.startswith("Bảng")
        run = p.add_run(text)
        run.italic, run.bold = True, False
        run.font.size = Pt(12)

    def table(self, number: int, title: str, headers: List[str], rows: List[List[Any]], widths_cm: List[float], font_size: float = 10.5,
              result_col: Optional[int] = None):
        self.caption(f"Bảng {number}. {title}")
        table = self.doc.add_table(rows=1, cols=len(headers))
        table.style = "Table Grid"
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = False
        for index, header in enumerate(headers):
            cell = table.rows[0].cells[index]
            self._cell(cell, header, bold=True, size=font_size, fill="D9D9D9", align=WD_ALIGN_PARAGRAPH.CENTER)
        self._repeat_header(table.rows[0])
        for values in rows:
            cells = table.add_row().cells
            for index, value in enumerate(values):
                fill = None
                if result_col is not None and index == result_col:
                    fill = {"Pass": "C6EFCE", "Fail": "FFC7CE", "N/A": "EDEDED"}.get(str(value))
                numeric = isinstance(value, (int, float))
                self._cell(cells[index], "" if value is None else str(value), size=font_size, fill=fill,
                           align=WD_ALIGN_PARAGRAPH.CENTER if numeric or fill else WD_ALIGN_PARAGRAPH.LEFT)
        for row in table.rows:
            for index, width in enumerate(widths_cm):
                row.cells[index].width = Cm(width)
        self.doc.add_paragraph().paragraph_format.space_after = Pt(2)
        return table

    @staticmethod
    def _repeat_header(row):
        tr_pr = row._tr.get_or_add_trPr()
        header = OxmlElement("w:tblHeader")
        header.set(qn("w:val"), "true")
        tr_pr.append(header)

    @staticmethod
    def _cell(cell, text: str, *, bold=False, size=10.5, fill=None, align=WD_ALIGN_PARAGRAPH.LEFT):
        cell.text = ""
        p = cell.paragraphs[0]
        p.alignment = align
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = 1.1
        p.paragraph_format.first_line_indent = None
        run = p.add_run(text)
        run.bold = bold
        run.font.size = Pt(size)
        if fill:
            shading = OxmlElement("w:shd")
            shading.set(qn("w:val"), "clear")
            shading.set(qn("w:color"), "auto")
            shading.set(qn("w:fill"), fill)
            cell._tc.get_or_add_tcPr().append(shading)

    def figure(self, number: int, path: str, title: str, width_cm: float = 15.5):
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.keep_with_next = True
        p.add_run().add_picture(path, width=Cm(width_cm))
        self.caption(f"Hình {number}. {title}")

    def page_break(self):
        self.doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    def toc(self, entries: Sequence[str]):
        """Static contents list (no field: a TOC field makes Word ask to update fields every time the file opens)."""
        for entry in entries:
            p = self.doc.add_paragraph()
            p.paragraph_format.space_after = Pt(2)
            p.paragraph_format.left_indent = Cm(0.8 if entry.startswith(" ") else 0)
            p.add_run(entry.strip())

    # charts -------------------------------------------------------------------
    def chart_modules(self, modules: List[Dict[str, Any]]) -> str:
        labels = [m["function"] for m in modules]
        fig, ax = plt.subplots(figsize=(8.6, 4.8), dpi=200)
        left = [0] * len(modules)
        for key in ("Pass", "Fail", "N/A"):
            values = [m[key] for m in modules]
            bars = ax.barh(labels, values, left=left, color=COLORS[key], label=key, edgecolor="white", linewidth=0.6)
            for bar, value, start in zip(bars, values, left):
                if value:
                    ax.text(start + value / 2, bar.get_y() + bar.get_height() / 2, str(value), ha="center", va="center",
                            color="white", fontsize=8, fontweight="bold")
            left = [a + b for a, b in zip(left, values)]
        ax.invert_yaxis()
        ax.set_xlabel("Số test case", fontsize=9)
        ax.tick_params(labelsize=8.5)
        ax.spines[["top", "right"]].set_visible(False)
        ax.legend(ncol=3, loc="lower center", bbox_to_anchor=(0.5, 1.0), frameon=False, fontsize=9)
        fig.tight_layout()
        path = os.path.join(self.figures_dir, "ket-qua-theo-phan-he.png")
        fig.savefig(path)
        plt.close(fig)
        return path

    def chart_unit(self, unit: List[Dict[str, Any]]) -> str:
        rows = [u for u in unit if u.get("pass") is not None]
        labels = [u["layer"] for u in rows]
        fig, ax = plt.subplots(figsize=(8.6, 3.2), dpi=200)
        left = [0] * len(rows)
        for key, color in (("pass", COLORS["Pass"]), ("fail", COLORS["Fail"]), ("skip", COLORS["N/A"])):
            values = [u.get(key) or 0 for u in rows]
            ax.barh(labels, values, left=left, color=color, label={"pass": "Pass", "fail": "Fail", "skip": "Bỏ qua (skip)"}[key])
            left = [a + b for a, b in zip(left, values)]
        for index, total in enumerate(left):
            ax.text(total + max(left) * 0.01, index, str(total), va="center", fontsize=8)
        ax.invert_yaxis()
        ax.set_xlabel("Số test", fontsize=9)
        ax.tick_params(labelsize=8.5)
        ax.spines[["top", "right"]].set_visible(False)
        ax.legend(ncol=3, loc="lower center", bbox_to_anchor=(0.5, 1.0), frameon=False, fontsize=9)
        fig.tight_layout()
        path = os.path.join(self.figures_dir, "kiem-thu-don-vi.png")
        fig.savefig(path)
        plt.close(fig)
        return path

    def chart_causes(self, defects: List[Dict[str, Any]]) -> Optional[str]:
        counts = Counter(d["cause"] for d in defects)
        if not counts:
            return None
        labels = list(counts)
        fig, ax = plt.subplots(figsize=(6.0, 3.4), dpi=200)
        bars = ax.bar(labels, [counts[l] for l in labels], color=[CAUSE_COLORS.get(l, "#777777") for l in labels], width=0.55)
        for bar in bars:
            ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.05, str(int(bar.get_height())), ha="center", fontsize=9)
        ax.set_ylabel("Số lỗi (Fail)", fontsize=9)
        ax.tick_params(labelsize=9)
        ax.spines[["top", "right"]].set_visible(False)
        fig.tight_layout()
        path = os.path.join(self.figures_dir, "loi-theo-nguyen-nhan.png")
        fig.savefig(path)
        plt.close(fig)
        return path


def load(path: str) -> Any:
    with open(path, encoding="utf-8-sig") as handle:
        return json.load(handle)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--evidence", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    ev = args.evidence
    summary = load(os.path.join(ev, "workbook-summary.json"))
    manifest = load(os.path.join(ev, "main-head", "manifest.json"))
    causes = load(os.path.join(ev, "fail-causes.json")) if os.path.exists(os.path.join(ev, "fail-causes.json")) else {}
    narrative = load(os.path.join(ev, "report-notes.json")) if os.path.exists(os.path.join(ev, "report-notes.json")) else {}
    env = manifest["environment"]
    rows: List[Dict[str, Any]] = summary["rows"]
    defects: List[Dict[str, Any]] = summary["defect_rows"]
    unit: List[Dict[str, Any]] = summary["unit"]
    acceptance = summary["acceptance"]
    sha, short = env["git_sha"], env["git_sha"][:8]
    # The branch point is the SHA of the baseline run on main (old scripts); origin/main may move during the run.
    baseline_manifest = os.path.join(ev, "main-head-baseline", "manifest.json")
    base = (narrative.get("base_sha") or (load(baseline_manifest)["environment"]["git_sha"] if os.path.exists(baseline_manifest)
                                          else env["origin_main_sha"]))

    modules: "OrderedDict[str, Dict[str, Any]]" = OrderedDict()
    for row in rows:
        m = modules.setdefault(row["sheet"], {"sheet": row["sheet"], "function": row["function"], "Pass": 0, "Fail": 0, "N/A": 0, "rows": []})
        m[row["result"]] += 1
        m["rows"].append(row)
    total = len(rows)
    passed, failed, na = (sum(m[k] for m in modules.values()) for k in ("Pass", "Fail", "N/A"))
    executed = passed + failed
    assert (passed, failed, na) == (summary["pass"], summary["fail"], summary["na"]), "Word counts differ from the workbook"

    r = Report(ev)
    doc = r.doc
    # Title page --------------------------------------------------------------------
    for text, size, bold, space in (("BÁO CÁO KIỂM THỬ HỆ THỐNG", 20, True, 60), ("StoryCraft: nền tảng đọc và sáng tác truyện (Ephurin Novel Platform)", 14, False, 12),
                                    (f"Mã nguồn được kiểm: {short} (nhánh {env['git_branch']}, tách từ main {base[:8]})", 12, False, 6),
                                    (f"Thời gian chạy: {manifest['started_at'][:10]}", 12, False, 6)):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(space)
        run = p.add_run(text)
        run.bold, run.font.size = bold, Pt(size)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(36)
    run = p.add_run(f"{total} test case hệ thống · {passed} Pass · {failed} Fail · {na} N/A")
    run.bold, run.font.size = True, Pt(13)
    r.page_break()
    p = doc.add_paragraph()
    run = p.add_run("MỤC LỤC")
    run.bold, run.font.size = True, Pt(14)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r.toc(["1. Mục tiêu, phạm vi và đối tượng kiểm thử", "2. Môi trường và dữ liệu kiểm thử", "3. Phương pháp và các cấp kiểm thử",
           "4. Kết quả kiểm thử đơn vị", "5. Kết quả kiểm thử hệ thống theo phân hệ"] +
          [f"    5.{i}. {m['function']}" for i, m in enumerate(modules.values(), start=1)] +
          ["6. Kết quả kiểm thử giao diện", "7. Lỗi phát hiện và nguyên nhân", "8. Đánh giá mức đáp ứng yêu cầu",
           "9. Hạn chế và hướng khắc phục", "10. Kết luận"])
    r.page_break()

    # 1 -----------------------------------------------------------------------------
    r.heading("1. Mục tiêu, phạm vi và đối tượng kiểm thử")
    r.para("Báo cáo này trình bày kết quả kiểm thử hệ thống StoryCraft sau đợt làm lại giao diện độc giả và chuyển URL sang tiếng Việt. "
           "Mục tiêu là xác nhận các yêu cầu trong tài liệu đặc tả (SRS) được đáp ứng, phát hiện các chỗ mã nguồn còn lệch đặc tả, "
           "và để lại bằng chứng có thể chạy lại được cho từng kết luận.")
    r.para("Đối tượng kiểm thử gồm ba thành phần chạy trên cùng một mã nguồn: ứng dụng web (React, Vite), máy chủ API (Node.js, Express, "
           "PostgreSQL và MongoDB) và dịch vụ AI (Python, FastAPI). Phạm vi bao phủ mười phân hệ theo danh mục test case "
           "docs/testing/srs-test-cases.md, cộng thêm các chức năng đã có mã nguồn nhưng chưa có test case trước đợt này: "
           "xác nhận email khi đăng ký, Admin duyệt xuất bản lần đầu, đánh dấu theo dòng, bình luận theo đoạn, đánh giá truyện, "
           "chuông thông báo truyện, diễn đàn thảo luận và kháng nghị khoá tài khoản.")
    r.para("Ngoài phạm vi: kiểm thử tải ở quy mô 10.000 người dùng, cấu hình hạ tầng production (HTTPS, sao lưu, uptime), ứng dụng di động, "
           "thông báo đẩy qua FCM và các lời gọi tới nhà cung cấp LLM thật. Các mục này vẫn có dòng trong bảng kết quả với trạng thái N/A và lý do cụ thể.")

    # 2 -----------------------------------------------------------------------------
    r.heading("2. Môi trường và dữ liệu kiểm thử")
    t_env = r.next_table()
    r.para(f"Toàn bộ kiểm thử chạy trên một máy Windows, với cấu hình ở Bảng {t_env}. Mỗi script tạo cơ sở dữ liệu PostgreSQL và MongoDB riêng "
           "(tên dạng ephurin_test_*), dựng API và bản build production của web trên cổng riêng, rồi xoá cơ sở dữ liệu sau khi chạy xong. "
           "Cơ sở dữ liệu dùng chung ephurin chỉ được đọc để lấy dấu vân tay (fingerprint) trước và sau mỗi lần chạy; hai giá trị phải trùng nhau.")
    if env["origin_main_sha"] != base:
        tested = narrative.get("tested_desc") or (f"Commit được kiểm là main {base[:8]} cộng một commit chỉ sửa script kiểm thử và danh mục test case; "
                                                  f"mã sản phẩm giống hệt main {base[:8]}.")
        r.para(f"{tested} Trong lúc chạy, origin/main đã tiến tới {env['origin_main_sha'][:8]}; các thay đổi sau {base[:8]} không nằm trong lần kiểm thử này "
               + (narrative.get("main_moved", "") or ""))
    elif narrative.get("tested_desc"):
        r.para(f"{narrative['tested_desc']} Lúc chạy, origin/main vẫn là {base[:8]}, nên lần kiểm thử này bao gồm toàn bộ main.")
    r.table(t_env, "Môi trường kiểm thử", ["Thành phần", "Giá trị"], [
        ["Mã nguồn", f"{sha} (nhánh {env['git_branch']}, tách từ main {base}); origin/main lúc chạy {env['origin_main_sha']}; thay đổi chưa commit: {env['git_dirty_tracked']}"],
        ["Hệ điều hành", env["os"]],
        ["Node.js / npm / Python", f"{env['node']} / {env['npm']} / {env['python']}"],
        ["Trình duyệt", env["browser"]],
        ["PostgreSQL / MongoDB", f"{env['postgres']} / {env['mongodb']}"],
        ["Hộp thư thử", "Mailpit (profile dev-mail của docker-compose) nhận email xác nhận đăng ký"],
        ["Nhà cung cấp LLM", "Giả lập trong runner (trả 503, treo quá thời gian, đóng cổng); không gọi nhà cung cấp thật"],
        ["Cổng thanh toán", "Cổng nạp giả của dự án (PAYMENT_GATEWAY=mock)"],
    ], [4.5, 11.5])
    t_seed = r.next_table()
    r.para(f"Dữ liệu là bộ seed demo của dự án (backend/src/scripts/seed-sample-stories.ts), nạp mới vào mỗi cơ sở dữ liệu tạm. "
           f"Bảng {t_seed} liệt kê các tài khoản dùng trong kiểm thử. Mật khẩu demo chỉ được truyền qua biến môi trường của lần chạy "
           "và không được ghi vào tài liệu. Tài khoản phát sinh trong lúc chạy (độc giả mới, tác giả thứ hai, admin thứ hai) chỉ tồn tại trong cơ sở dữ liệu tạm.")
    r.table(t_seed, "Tài khoản seed dùng trong kiểm thử", ["Email", "Vai trò", "Dùng cho"], [list(a) for a in SEED_ACCOUNTS], [5.2, 2.3, 8.5])

    # 3 -----------------------------------------------------------------------------
    r.heading("3. Phương pháp và các cấp kiểm thử")
    t_levels = r.next_table()
    r.para(f"Kiểm thử được tổ chức theo bốn cấp, trình bày ở Bảng {t_levels}. Mỗi cấp có công cụ và nguồn bằng chứng riêng, "
           "nhưng tất cả cùng chạy trên một commit để kết quả so sánh được với nhau.")
    r.table(t_levels, "Các cấp kiểm thử", ["Cấp", "Công cụ", "Nội dung kiểm tra"], [
        ["Đơn vị và tích hợp", "tsc, node:test, tsx, pytest, unittest", "Kiểu dữ liệu; logic web; dịch vụ backend trên DB tạm; dịch vụ AI; cơ chế chặn DB thật của script E2E"],
        ["Hệ thống qua API", "Runner SRS (Python, httpx) trên stack tạm", "Mỗi test case trong danh mục SRS gọi API thật, đối chiếu mã HTTP, mã lỗi và dữ liệu trong PostgreSQL/MongoDB"],
        ["Giao diện", "Microsoft Edge headless qua CDP; Playwright", "Smoke ở 3 độ rộng (375/390/1440 px) × 2 giao diện (sáng/tối); bộ test trình duyệt được bảo trì của Studio và Reader"],
        ["Luồng nghiệp vụ", "Script social, discovery trên trình duyệt thật", "Đi hết luồng của độc giả như người dùng, kiểm tra request và bản ghi trong cơ sở dữ liệu ở từng bước"],
    ], [3.3, 4.7, 8.0])
    r.para("Tiêu chí đánh giá cho mỗi test case:", align=WD_ALIGN_PARAGRAPH.LEFT)
    r.bullets(["Pass: mọi lần chạy đều đạt kết quả mong đợi.",
               "Fail: có ít nhất một lần chạy không đạt. Mỗi Fail được xếp vào một trong bốn nhóm nguyên nhân: lỗi sản phẩm, script test cũ, môi trường, chưa triển khai.",
               "N/A: không chạy được với lý do cụ thể (thiếu hạ tầng ở local, chức năng chưa triển khai, hoặc điều khiển đã bị bỏ khỏi giao diện). Không ghi Pass khi không có lần chạy thật."])
    r.para("Mỗi script hệ thống và giao diện được chạy hai lần liên tiếp trên hai cơ sở dữ liệu tạm khác nhau, để chứng minh kết quả lặp lại được "
           "và việc chạy lại không phụ thuộc dữ liệu của lần trước. Trước lần chạy chính, bộ script cũ đã được chạy một lần trên main "
           f"{base[:8]} để làm mốc. Các script giao diện cũ dừng ngay ở bước đăng nhập vì giao diện đã thay đổi, "
           "nên đã được sửa cách tìm phần tử và đường dẫn, còn điều kiện kiểm tra giữ nguyên.")
    for text in narrative.get("history", []):
        r.para(text)

    # 4 -----------------------------------------------------------------------------
    r.heading("4. Kết quả kiểm thử đơn vị")
    t_unit = r.next_table()
    f_unit = r.next_figure()
    unit_pass = sum(u.get("pass") or 0 for u in unit)
    unit_fail = sum(u.get("fail") or 0 for u in unit)
    unit_skip = sum(u.get("skip") or 0 for u in unit)
    ok_steps = sum(1 for u in unit if u["exit"] == 0)
    r.para(f"Bảng {t_unit} tổng hợp {len(unit)} lệnh của cấp đơn vị và tích hợp: tổng cộng {unit_pass} test pass, {unit_fail} test fail và "
           f"{unit_skip} test bỏ qua; {ok_steps}/{len(unit)} lệnh kết thúc với mã thoát 0. Hình {f_unit} so sánh số test theo từng tầng.")
    r.table(t_unit, "Kết quả kiểm thử đơn vị và tích hợp", ["Tầng", "Lệnh", "Exit", "Pass", "Fail", "Skip", "Giây"],
            [[u["layer"], u["command"][:70] + ("…" if len(u["command"]) > 70 else ""), u["exit"],
              "—" if u.get("pass") is None else u["pass"], "—" if u.get("fail") is None else u["fail"],
              "—" if u.get("skip") is None else u["skip"], u["seconds"]] for u in unit],
            [4.2, 5.9, 1.1, 1.3, 1.1, 1.1, 1.3], font_size=9.5)
    r.figure(f_unit, r.chart_unit(unit), "Số test theo tầng kiểm thử đơn vị")
    for u in unit:
        if u["exit"] != 0:
            c = causes.get(f"UNIT:{u['name']}", {})
            r.para(f"Lệnh {u['name']} kết thúc với mã thoát {u['exit']} do {len(u['failing']) or 'một số'} test không đạt "
                   f"({'; '.join(u['failing'])}). {c.get('analysis', '')} Nhóm nguyên nhân: {c.get('cause', 'chưa phân loại').lower()}.")

    # 5 -----------------------------------------------------------------------------
    r.heading("5. Kết quả kiểm thử hệ thống theo phân hệ")
    t_sys = r.next_table()
    f_sys = r.next_figure()
    r.para(f"Bảng {t_sys} tổng hợp {total} test case hệ thống của mười phân hệ: {passed} Pass, {failed} Fail và {na} N/A. "
           f"Tính trên {executed} test case đã chạy được, tỉ lệ đạt là {passed / executed:.1%}. Hình {f_sys} thể hiện cùng số liệu theo từng phân hệ.")
    r.table(t_sys, "Kết quả kiểm thử hệ thống theo phân hệ", ["Phân hệ", "Tổng", "Pass", "Fail", "N/A"],
            [[m["function"], m["Pass"] + m["Fail"] + m["N/A"], m["Pass"], m["Fail"], m["N/A"]] for m in modules.values()] +
            [["Tổng", total, passed, failed, na]], [8.0, 2.0, 2.0, 2.0, 2.0])
    r.figure(f_sys, r.chart_modules(list(modules.values())), "Kết quả kiểm thử theo phân hệ")
    for index, m in enumerate(modules.values(), start=1):
        r.heading(f"5.{index}. {m['function']}", level=2)
        note = narrative.get("modules", {}).get(m["sheet"], "")
        fails = [row for row in m["rows"] if row["result"] == "Fail"]
        nas = [row for row in m["rows"] if row["result"] == "N/A"]
        text = (f"Phân hệ có {len(m['rows'])} test case: {m['Pass']} Pass, {m['Fail']} Fail, {m['N/A']} N/A. {note}").strip()
        r.para(text)
        sample = fails[:2] + [row for row in m["rows"] if row["result"] == "Pass" and row["type"] in ("API", "Luồng")][:3 - min(2, len(fails))]
        if sample:
            t_mod = r.next_table()
            r.para(f"Bảng {t_mod} nêu {len(sample)} test case tiêu biểu của phân hệ, kèm kết quả thực tế ghi từ lần chạy.", )
            r.table(t_mod, f"Test case tiêu biểu: {m['function']}", ["Mã", "Mục tiêu", "Kết quả thực tế", "Đánh giá"],
                    [[row["id"], row["objective"], row["testing"][:260] + ("…" if len(row["testing"]) > 260 else ""), row["result"]] for row in sample],
                    [1.6, 4.6, 7.9, 1.9], font_size=9.5, result_col=3)
        if nas:
            r.para("Các test case N/A: " + "; ".join(f"{row['id']} ({row['testing'].split(':')[0]})" for row in nas) + ".", align=WD_ALIGN_PARAGRAPH.LEFT, size=11.5)

    # 6 -----------------------------------------------------------------------------
    r.heading("6. Kết quả kiểm thử giao diện")
    t_ui = r.next_table()
    smoke_rows = [row for row in rows if row["type"] in ("Giao diện", "Luồng")]
    smoke_pass = sum(1 for row in smoke_rows if row["result"] == "Pass")
    r.para(f"Kiểm thử giao diện gồm hai phần. Phần thứ nhất là các test case giao diện và luồng trong mười phân hệ ở mục 5 "
           f"({len(smoke_rows)} test case, {smoke_pass} Pass), chạy trên Microsoft Edge ở ba độ rộng 375, 390 và 1440 px, mỗi độ rộng với giao diện sáng và tối. "
           f"Ở mỗi trang, script kiểm tra trang không tràn ngang, đúng giao diện sáng/tối, không hiện trạng thái lỗi, và chữ chương đạt tương phản tối thiểu 4,5:1. "
           f"Phần thứ hai là hai bộ test trình duyệt được bảo trì cùng mã nguồn (Studio cho tác giả, Reader cho độc giả và kiểm duyệt viên), "
           f"chạy từ một bản checkout sạch đúng commit {short}; kết quả ở Bảng {t_ui}.")
    ui_rows = []
    for kind, suite in acceptance.get("suites", {}).items():
        label = {"studio": "Studio", "reader": "Reader"}.get(kind, kind)
        for step in suite["steps"]:
            ui_rows.append([label, step["name"], step["exit"], "—" if step.get("pass") is None else step["pass"],
                            "—" if step.get("fail") is None else step["fail"], round(step.get("durationMs", 0) / 1000, 1),
                            "Pass" if step["exit"] == 0 else "Fail"])
    if ui_rows:
        r.table(t_ui, "Bộ kiểm thử giao diện được bảo trì", ["Bộ", "Bước", "Exit", "Pass", "Fail", "Giây", "Kết quả"], ui_rows,
                [1.8, 5.2, 1.3, 1.6, 1.4, 1.9, 2.8], font_size=9.5, result_col=6)
    else:
        r.para("Không có dữ liệu của bộ test trình duyệt được bảo trì trong lần chạy này.")
    shots = narrative.get("screenshots", [])
    for shot in shots:
        path = os.path.join(ev, shot["file"])
        if os.path.exists(path):
            number = r.next_figure()
            r.para(f"Hình {number} là {shot['text']}")
            r.figure(number, path, shot["caption"], width_cm=shot.get("width", 7.5 if "-375-" in shot["file"] else 15.0))

    # 7 -----------------------------------------------------------------------------
    r.heading("7. Lỗi phát hiện và nguyên nhân")
    if defects:
        t_def = r.next_table()
        f_def = r.next_figure()
        cause_counts = Counter(d["cause"] for d in defects)
        r.para(f"Bảng {t_def} liệt kê {len(defects)} lỗi (Fail) của lần chạy, mỗi lỗi kèm mức độ, nhóm nguyên nhân và đề xuất xử lý. "
               f"Phân bố theo nhóm nguyên nhân: " + ", ".join(f"{k}: {v}" for k, v in cause_counts.most_common()) +
               f" (Hình {f_def}).")
        r.table(t_def, "Danh sách lỗi phát hiện", ["Mã", "Phân hệ", "Mức độ", "Nhóm nguyên nhân", "Phân tích và đề xuất"],
                [[d["id"], d["module"], d["severity"], d["cause"], f"{d['analysis']} Đề xuất: {d['proposal']}".strip()] for d in defects],
                [1.6, 3.0, 1.6, 2.4, 7.4], font_size=9.5)
        r.figure(f_def, r.chart_causes(defects), "Số lỗi theo nhóm nguyên nhân", width_cm=11.0)
    else:
        r.para("Lần chạy này không có test case Fail và không có lệnh kiểm thử đơn vị nào thất bại, nên không có lỗi mở trong sheet Defects.")
    for text in narrative.get("fixed", []):
        r.para(text)
    for extra in narrative.get("observations", []):
        r.para(extra, bold_prefix="Phát hiện thêm ngoài test case: ")

    # 8 -----------------------------------------------------------------------------
    r.heading("8. Đánh giá mức đáp ứng yêu cầu")
    t_trace = r.next_table()
    catalogue_cases = sorted({case for row in rows for case in row["srs"]})
    routes = summary["routes"]
    r.para(f"Mỗi dòng kết quả gắn với một hoặc nhiều mã test case SRS, nhờ đó truy vết được ngược về mục trong đặc tả (sheet Traceability của workbook). "
           f"Lần chạy này phủ {len(catalogue_cases)} mã test case SRS. Ở phía mã nguồn, danh sách {routes['total']} route của API được đối chiếu với test: "
           f"{routes.get('srs', 0)} route được test case SRS hoặc script giao diện chạy trực tiếp, {routes.get('backend', 0)} route có test backend gọi tới, "
           f"và {routes.get('reason', 0)} route chưa có test, được ghi lý do (Bảng {t_trace}).")
    r.table(t_trace, "Mức truy vết route API", ["Nhóm", "Số route", "Ghi chú"], [
        ["Chạy bởi test case SRS / script giao diện", routes.get("srs", 0), "Đối chiếu đường dẫn gọi trong runner với mẫu route"],
        ["Có test backend gọi tới", routes.get("backend", 0), "Dò đường dẫn trong file *.test.ts; có thể nhận dư với đường dẫn ghép chuỗi"],
        ["Chưa có test, ghi lý do", routes.get("reason", 0), "Chủ yếu là gateway AI (cần ai-service), Google OAuth, VNPay, route định vị slug"],
        ["Tổng", routes["total"], ""],
    ], [7.0, 2.2, 6.8])
    for text in narrative.get("requirements", []):
        r.para(text)

    # 9 -----------------------------------------------------------------------------
    r.heading("9. Hạn chế và hướng khắc phục")
    r.bullets(narrative.get("limitations", []))

    # 10 ----------------------------------------------------------------------------
    r.heading("10. Kết luận")
    r.para(f"Lần kiểm thử trên commit {short} chạy {total} test case hệ thống ({passed} Pass, {failed} Fail, {na} N/A) cùng {len(unit)} lệnh kiểm thử đơn vị "
           f"({unit_pass} test pass) và hai bộ test giao diện được bảo trì. Mọi kết quả đến từ lần chạy thật trên cơ sở dữ liệu tạm; cơ sở dữ liệu dùng chung không thay đổi.")
    for text in narrative.get("conclusion", []):
        r.para(text)

    doc.save(args.out)
    print(json.dumps({"out": args.out, "tables": r.table_no, "figures": r.figure_no, "pass": passed, "fail": failed, "na": na}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
