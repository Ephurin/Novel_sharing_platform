"""
Extra sheets and lookups for scripts/build_system_test_report.py.

Everything here reads files the run already wrote (unit/summary.json and its logs, ci-acceptance/,
main-head/manifest.json, the runner evidence copied next to it) or the repository itself (the SRS
test-case catalogue, the backend route files and tests). Nothing is executed and nothing is invented:
a row without a source is reported as such.
"""

import json
import os
import re
from collections import Counter, OrderedDict
from typing import Any, Dict, Iterable, List, Optional, Tuple

from openpyxl.chart import BarChart, PieChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.chart.series import DataPoint
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

FONT = "Times New Roman"
THIN = Side(style="thin", color="000000")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
HEADER = PatternFill("solid", fgColor="D9D9D9")
TITLE = PatternFill("solid", fgColor="1F3864")
PASS_FILL = PatternFill("solid", fgColor="C6EFCE")
FAIL_FILL = PatternFill("solid", fgColor="FFC7CE")
NA_FILL = PatternFill("solid", fgColor="EDEDED")
RESULT_FILLS = {"Pass": PASS_FILL, "Fail": FAIL_FILL, "N/A": NA_FILL, "PASS": PASS_FILL, "FAIL": FAIL_FILL}
# Same three hues as the result fills, darker so they read on a chart (green / red / grey).
CHART_COLORS = {"Pass": "4E9A5B", "Fail": "C0504D", "N/A": "A6A6A6"}

CAUSE_GROUPS = ("Lỗi sản phẩm", "Script test cũ", "Môi trường", "Chưa triển khai")


def cell_style(cell, *, bold=False, fill=None, align="left", wrap=True, color=None, size=11, border=True):
    cell.font = Font(name=FONT, size=size, bold=bold, color=color)
    cell.alignment = Alignment(horizontal=align, vertical="center", wrap_text=wrap)
    if fill:
        cell.fill = fill
    if border:
        cell.border = BORDER


def link(cell, target: Optional[str], text: Optional[str] = None):
    """Relative hyperlink from the workbook folder; the caller checks that the file exists."""
    if not target:
        return
    cell.value = text or target
    cell.hyperlink = target.replace("\\", "/")
    cell.font = Font(name=FONT, size=11, color="0563C1", underline="single")


def table(ws, start_row: int, headers: List[str], rows: Iterable[List[Any]], widths: Optional[List[int]] = None,
          result_col: Optional[int] = None) -> int:
    for index, header in enumerate(headers, start=2):
        cell_style(ws.cell(row=start_row, column=index, value=header), bold=True, fill=HEADER, align="center")
    row = start_row
    for row, values in enumerate(rows, start=start_row + 1):
        for index, value in enumerate(values, start=2):
            cell = ws.cell(row=row, column=index)
            if isinstance(value, tuple) and len(value) == 2 and value[0] == "link":
                cell_style(cell)
                link(cell, value[1])
            elif isinstance(value, tuple) and len(value) == 3 and value[0] == "link":
                cell_style(cell)
                link(cell, value[1], value[2])
            else:
                cell.value = value
                cell_style(cell, align="center" if isinstance(value, (int, float)) else "left")
        if result_col is not None:
            result = ws.cell(row=row, column=result_col + 2)
            fill = RESULT_FILLS.get(str(result.value))
            if fill:
                result.fill = fill
                result.alignment = Alignment(horizontal="center", vertical="center")
    if widths:
        for index, width in enumerate(widths, start=2):
            ws.column_dimensions[get_column_letter(index)].width = width
    ws.column_dimensions["A"].width = 2
    ws.freeze_panes = ws.cell(row=start_row + 1, column=2)
    last_col = get_column_letter(len(headers) + 1)
    if row > start_row:
        ws.auto_filter.ref = f"B{start_row}:{last_col}{row}"
    landscape(ws)
    return row


def landscape(ws):
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_options.gridLines = False


# Unit layer -------------------------------------------------------------------
def parse_counts(text: str) -> Dict[str, Optional[int]]:
    """pass / fail / skip counts from node:test, pytest or unittest output; None when the tool prints none (tsc)."""
    counts: Dict[str, Optional[int]] = {"pass": None, "fail": None, "skip": None, "total": None}
    node = {key: re.findall(rf"^(?:ℹ|#) {key} (\d+)$", text, re.M) for key in ("tests", "pass", "fail", "skipped")}
    if node["pass"]:
        counts.update(total=int(node["tests"][-1]) if node["tests"] else None, **{"pass": int(node["pass"][-1]),
                      "fail": int(node["fail"][-1]) if node["fail"] else 0, "skip": int(node["skipped"][-1]) if node["skipped"] else 0})
        return counts
    # pytest summary, e.g. "664 passed, 42 skipped, 468 deselected, 4 warnings, 37 subtests passed in 27.07s"
    pytest_line = re.findall(r"^=*\s*(\d+ (?:passed|failed|error)[^\n]*) in [\d.]+s", text, re.M)
    if pytest_line:
        line = re.sub(r"\d+ subtests? (?:passed|failed)", "", pytest_line[-1])
        parts = dict((word, int(number)) for number, word in re.findall(r"(\d+) (passed|failed|skipped|errors?)\b", line))
        counts.update({"pass": parts.get("passed", 0), "fail": parts.get("failed", 0) + parts.get("error", 0) + parts.get("errors", 0),
                       "skip": parts.get("skipped", 0)})
        counts["total"] = counts["pass"] + counts["fail"] + counts["skip"]
        return counts
    ran = re.findall(r"^Ran (\d+) tests?", text, re.M)
    if ran:
        total = int(ran[-1])
        skipped = re.search(r"skipped=(\d+)", text)
        failures = sum(int(n) for n in re.findall(r"(?:failures|errors)=(\d+)", text))
        skip = int(skipped.group(1)) if skipped else 0
        counts.update(total=total, fail=failures, skip=skip, **{"pass": total - failures - skip})
    return counts


def failing_tests(text: str) -> List[str]:
    names = re.findall(r"^not ok \d+ - (.+)$", text, re.M)
    names += re.findall(r"^FAILED (\S+)", text, re.M)
    return [name.strip() for name in names]


UNIT_LAYERS = {
    "web-typecheck": "Phân tích tĩnh (TypeScript web)", "backend-typecheck": "Phân tích tĩnh (TypeScript backend)",
    "web-logic": "Unit test web (logic, không trình duyệt)", "backend-isolated": "Unit + tích hợp backend (DB tạm)",
    "ai-service-pytest": "Unit test ai-service (pytest)", "e2e-refusal": "Test chặn DB thật của script E2E",
}


def load_unit(summary_path: str, out_dir: str) -> List[Dict[str, Any]]:
    with open(summary_path, encoding="utf-8-sig") as handle:
        steps = json.load(handle)
    unit_dir = os.path.dirname(os.path.abspath(summary_path))
    rows = []
    for step in steps if isinstance(steps, list) else [steps]:
        # run.ps1 writes each log next to summary.json; only the file name of the recorded path is needed.
        log_abs = os.path.join(unit_dir, os.path.basename(step["log"].replace("\\", "/")))
        text = open(log_abs, encoding="utf-8-sig", errors="replace").read() if os.path.exists(log_abs) else ""
        rows.append({**step, "layer": UNIT_LAYERS.get(step["name"], step["name"]), **parse_counts(text),
                     "failing": failing_tests(text), "log_rel": os.path.relpath(log_abs, out_dir).replace("\\", "/"),
                     "log_exists": os.path.exists(log_abs)})
    return rows


# UI acceptance ---------------------------------------------------------------
def load_acceptance(folder: str, out_dir: str) -> Dict[str, Any]:
    result: Dict[str, Any] = {"summary": [], "suites": {}}
    summary = os.path.join(folder, "summary.json")
    if os.path.exists(summary):
        with open(summary, encoding="utf-8-sig") as handle:
            data = json.load(handle)
        result["summary"] = data if isinstance(data, list) else [data]
    for kind in ("studio", "reader"):
        manifest = os.path.join(folder, f"{kind}-manifest.json")
        if not os.path.exists(manifest):
            continue
        with open(manifest, encoding="utf-8-sig") as handle:
            data = json.load(handle)
        shots_dir = os.path.join(folder, f"{kind}-screenshots")
        # Browser suites write one sub-folder per test file: list the images themselves.
        shots = sorted(os.path.relpath(os.path.join(root, name), shots_dir)
                       for root, _, names in os.walk(shots_dir) for name in names if name.lower().endswith((".png", ".jpg")))
        logs_dir = os.path.join(folder, f"{kind}-logs")
        steps = []
        for step in data.get("steps", []):
            log = os.path.join(logs_dir, f"{step['name']}.log")
            text = open(log, encoding="utf-8", errors="replace").read() if os.path.exists(log) else ""
            steps.append({**step, **parse_counts(text), "failing": failing_tests(text),
                          "log_rel": os.path.relpath(log, out_dir).replace("\\", "/") if os.path.exists(log) else None})
        result["suites"][kind] = {**data, "steps": steps,
                                  "screenshots": [os.path.relpath(os.path.join(shots_dir, s), out_dir).replace("\\", "/") for s in shots]}
    return result


# SRS catalogue ---------------------------------------------------------------
def srs_catalogue(repo: str) -> "OrderedDict[str, Dict[str, str]]":
    """docs/testing/srs-test-cases.md: test-case id → module, SRS source, check, expectation, how it runs."""
    path = os.path.join(repo, "docs", "testing", "srs-test-cases.md")
    rows: "OrderedDict[str, Dict[str, str]]" = OrderedDict()
    module = ""
    for line in open(path, encoding="utf-8").read().splitlines():
        heading = re.match(r"^## \d+\. (.+)$", line)
        if heading:
            module = heading.group(1).strip()
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) >= 5 and re.match(r"^TC-[A-Z]+-\d+$", cells[0]):
            rows[cells[0]] = {"module": module, "source": cells[1], "check": cells[2], "expected": cells[3], "how": cells[4]}
    return rows


# Route inventory --------------------------------------------------------------
ROUTE_RE = re.compile(r"(\w+)\.(get|post|put|patch|delete)\(\s*\n?\s*['\"`]([^'\"`]+)['\"`]", re.M)


def route_inventory(repo: str) -> List[Dict[str, str]]:
    """Every Express route of backend/src/modules with the prefix it is mounted under in app.ts."""
    backend = os.path.join(repo, "backend", "src")
    app = open(os.path.join(backend, "app.ts"), encoding="utf-8").read()
    mounts: Dict[str, List[str]] = {}
    for prefix, router in re.findall(r"app\.use\(\s*(?:`\$\{env\.API_PREFIX\}([^`]*)`|env\.API_PREFIX)\s*,\s*(\w+)\s*\)", app):
        mounts.setdefault(router, []).append(prefix or "")
    # Routers mounted inside another router (adminRoutes.use(adminOperationsRoutes), commentsRoutes.use(commentThreadsRoutes)).
    nested: Dict[str, str] = {}
    sources: Dict[str, str] = {}
    for folder, _, files in os.walk(os.path.join(backend, "modules")):
        for name in files:
            if name.endswith(".ts") and ".test." not in name and not name.endswith(".d.ts"):
                text = open(os.path.join(folder, name), encoding="utf-8").read()
                sources[os.path.relpath(os.path.join(folder, name), repo).replace("\\", "/")] = text
                for parent, child in re.findall(r"(\w+)\.use\(\s*(\w+Routes)\s*\)", text):
                    nested[child] = parent
    routes = []
    for path, text in sources.items():
        for router, method, route in ROUTE_RE.findall(text):
            if not router.endswith(("Routes", "Router", "router")):
                continue
            owner = router
            while owner not in mounts and owner in nested:
                owner = nested[owner]
            for prefix in mounts.get(owner, [None]):
                full = None if prefix is None else "/" + "/".join(part for part in (prefix + route).split("/") if part)
                routes.append({"method": method.upper(), "path": full or route, "mounted": full is not None, "file": path, "router": router})
    unique = OrderedDict(((r["method"], r["path"]), r) for r in routes)
    return sorted(unique.values(), key=lambda r: (r["path"], r["method"]))


def template_regex(path: str) -> "re.Pattern[str]":
    parts = []
    for segment in path.strip("/").split("/"):
        parts.append(r"[^/?#]+" if segment.startswith(":") else re.escape(segment))
    return re.compile("^/" + "/".join(parts) + "$")


CALL_RE = re.compile(r"\.(?:call|api)\(\s*\"(GET|POST|PUT|PATCH|DELETE)\",\s*f?\"([^\"]+)\"")


def runner_coverage(repo: str) -> Dict[Tuple[str, str], List[str]]:
    """Calls made by each SRS check (method, normalised path) → test-case ids, read from the runner source."""
    coverage: Dict[Tuple[str, str], List[str]] = {}

    def add(method: str, path: str, case: str):
        concrete = re.sub(r"\{[^}]+\}", "x", path.split("?")[0])
        coverage.setdefault((method, concrete), [])
        if case not in coverage[(method, concrete)]:
            coverage[(method, concrete)].append(case)

    srs = open(os.path.join(repo, "scripts", "run_srs_acceptance_e2e.py"), encoding="utf-8").read()
    helpers = {name: CALL_RE.findall(body) for name, body in re.findall(r"\n    def (\w+)\(self[^)]*\)[^:]*:\n(.*?)(?=\n    def |\n    # [A-Z]|\Z)", srs, re.S)}
    for name, body, case in re.findall(r"def (\w+)\(\):\n(.*?)\n\s+self\.record\(\"(TC-[A-Z]+-\d+)\"", srs, re.S):
        for method, path in CALL_RE.findall(body):
            add(method, path, case)
        for helper, calls in helpers.items():
            if f"self.{helper}(" in body:
                for method, path in calls:
                    add(method, path, case)
    smoke = os.path.join(repo, "scripts", "run_ui_smoke_matrix_e2e.py")
    if os.path.exists(smoke):
        for method, path in CALL_RE.findall(open(smoke, encoding="utf-8").read()):
            add(method, path, "TC-PAY-10")
    # Browser runners assert on the API responses the page makes (wait_for_response / responses): those routes run end to end.
    for script, label in (("run_reader_social_comment_preferences_e2e.py", "SOCIAL (giao diện)"),
                          ("run_reader_discovery_reading_state_e2e.py", "DISCOVERY (giao diện)")):
        path = os.path.join(repo, "scripts", script)
        if not os.path.exists(path):
            continue
        text = open(path, encoding="utf-8").read()
        for match in re.finditer(r"(?:wait_for_response|responses)\(\s*f?\"([^\"]+)\"(?:,\s*\"(GET|POST|PUT|PATCH|DELETE)\")?([^\n]*)", text):
            url, method, rest = match.group(1), match.group(2), match.group(3)
            predicate = re.search(r"item\[\"method\"\] == \"(GET|POST|PUT|PATCH|DELETE)\"", rest)
            if method or predicate:
                add(method or predicate.group(1), url, label)
                continue
            # Waits without a method filter: the request the flow makes at that point (read from the runner flow).
            for known, methods in (("/auth/login", ["POST"]), ("/follow", ["POST", "DELETE"]), ("/reading/history/me", ["PUT", "GET"])):
                if url.endswith(known):
                    for m in methods:
                        add(m, url, label)
                    break
            else:
                add("GET", url, label)
    return coverage


def backend_test_index(repo: str) -> Dict[str, str]:
    tests = {}
    for folder, _, files in os.walk(os.path.join(repo, "backend", "src")):
        for name in files:
            if ".test." in name and name.endswith(".ts"):
                tests[os.path.relpath(os.path.join(folder, name), repo).replace("\\", "/")] = open(os.path.join(folder, name), encoding="utf-8").read()
    return tests


def backend_tests_for(route: Dict[str, Any], tests: Dict[str, str]) -> List[str]:
    """Backend test files that call this route (string or template literal), most specific first."""
    segments = route["path"].strip("/").split("/")
    literal = [s for s in segments if not s.startswith(":")]
    if not literal:
        return []
    pattern = re.compile("/" + "/".join(r"(?:\$\{[^}]+\}|[^/'\"`?\s]+)" if s.startswith(":") else re.escape(s) for s in segments) + r"(?:['\"`?]|\$\{)")
    method = route["method"].lower()
    found = []
    for path, text in tests.items():
        if pattern.search(text) and (method in text.lower()):
            found.append(path)
    if not found:
        # Tests that build the path by concatenation ('/discussions/' + id + '/comments'): every literal segment
        # must appear as a path piece in the same file, together with the HTTP method.
        pieces = [f"/{segment}" for segment in literal]
        for path, text in tests.items():
            lowered = text.lower()
            if all(piece in text for piece in pieces) and f"/{literal[0]}" in text and method in lowered:
                found.append(path)
    return sorted(found, key=len)[:2]


UNTESTED_REASONS = [
    (r"/locator$", "Định vị theo slug: web gọi khi mở URL /truyen, /tac-gia, /thao-luan; chạy gián tiếp ở smoke/social/discovery (mọi trang mở theo slug), chưa có kiểm tra riêng"),
    (r"^/ai/", "Gateway AI: cần ai-service và provider LLM; chỉ chạy với provider giả trong test backend/ai-service"),
    (r"^/auth/google|/appeal-session/google", "Cần Google OAuth client thật (GOOGLE_OAUTH_CLIENT_ID)"),
    (r"^/auth/register/native", "Luồng đăng ký cho ứng dụng di động (mobile/ ngoài phạm vi)"),
    (r"^/media", "Tải ảnh/GIF: cần lưu trữ media; có test backend media.test.ts"),
    (r"^/moderator|/selections|/placements|/nominations|/selection-reconsiderations", "Vai trò Moderator/tuyển chọn: phủ bởi test backend *.postgres.test.ts trong bộ Reader acceptance"),
    (r"^/wallet/vnpay|vnpay", "Cổng VNPay sandbox: cần tài khoản sandbox, chưa có trên main"),
]


def untested_reason(path: str) -> str:
    for pattern, reason in UNTESTED_REASONS:
        if re.search(pattern, path):
            return reason
    return "Chưa có test case tự động ở mức API/UI; cần bổ sung"


# Sheets ------------------------------------------------------------------------
def build_dashboard(wb, totals: Dict[str, Dict[str, int]], features: List[Dict[str, Any]], meta: Dict[str, str], unit_rows: List[Dict[str, Any]],
                    acceptance: Dict[str, Any]) -> None:
    ws = wb.create_sheet("Dashboard", 0)
    ws.sheet_view.showGridLines = False
    widths = {"A": 2, "B": 30, "C": 14, "D": 14, "E": 14, "F": 14, "G": 4, "H": 16, "I": 16, "J": 16, "K": 16, "L": 16}
    for col, width in widths.items():
        ws.column_dimensions[col].width = width
    ws.merge_cells("B2:L2")
    ws["B2"] = "Báo cáo kiểm thử hệ thống: StoryCraft (Ephurin Novel Platform)"
    cell_style(ws["B2"], bold=True, fill=TITLE, color="FFFFFF", size=16, align="left", border=False)
    ws.row_dimensions[2].height = 30
    total = sum(sum(t.values()) for t in totals.values())
    passed = sum(t["Pass"] for t in totals.values())
    failed = sum(t["Fail"] for t in totals.values())
    na = sum(t["N/A"] for t in totals.values())
    executed = passed + failed
    tiles = [("Tổng test case", total, None), ("Pass", passed, PASS_FILL), ("Fail", failed, FAIL_FILL), ("N/A", na, NA_FILL),
             ("Tỉ lệ Pass (trên số đã chạy)", f"{passed / executed:.1%}" if executed else "—", None)]
    # One tile per column pair keeps the numbers large on screen and in print.
    positions = ["B", "D", "F", "H", "J"]
    for (label, value, fill), col in zip(tiles, positions):
        nxt = get_column_letter(ws[f"{col}4"].column + 1)
        ws.merge_cells(f"{col}4:{nxt}4")
        ws.merge_cells(f"{col}5:{nxt}6")
        ws[f"{col}4"] = label
        ws[f"{col}5"] = value
        for row in (4, 5, 6):
            for c in (col, nxt):
                cell_style(ws[f"{c}{row}"], fill=fill or PatternFill("solid", fgColor="F2F2F2"), align="center", bold=row != 4, size=11 if row == 4 else 20)
    ws.row_dimensions[5].height = 22
    ws.row_dimensions[6].height = 22
    # Run facts
    facts = [("Mã nguồn được kiểm", meta["sha"]), ("Nhánh / origin/main", meta["branch"]), ("Thời gian chạy", meta["when"]),
             ("Môi trường", meta["env"]), ("Nguồn số liệu", "main-head/manifest.json, unit/summary.json, ci-acceptance/summary.json (chỉ đọc lại, không nhập tay)")]
    row = 8
    for label, value in facts:
        ws[f"B{row}"] = label
        cell_style(ws[f"B{row}"], bold=True, fill=HEADER)
        ws.merge_cells(f"C{row}:L{row}")
        ws[f"C{row}"] = value
        for col in "CDEFGHIJKL":
            cell_style(ws[f"{col}{row}"])
        row += 1
    # Per-module table (chart source) with links to each sheet
    row += 1
    start = row
    headers = ["Phân hệ", "Pass", "Fail", "N/A", "Tổng", "Sheet"]
    for index, header in enumerate(headers):
        cell_style(ws.cell(row=row, column=2 + index, value=header), bold=True, fill=HEADER, align="center")
    for feature in features:
        row += 1
        t = totals[feature["sheet"]]
        values = [feature["function"], t["Pass"], t["Fail"], t["N/A"], sum(t.values())]
        for index, value in enumerate(values):
            cell_style(ws.cell(row=row, column=2 + index, value=value), align="left" if index == 0 else "center")
        sheet_cell = ws.cell(row=row, column=7)
        cell_style(sheet_cell)
        sheet_cell.value = feature["sheet"]
        sheet_cell.hyperlink = f"#'{feature['sheet']}'!A1"
        sheet_cell.font = Font(name=FONT, size=11, color="0563C1", underline="single")
    end = row
    row += 1
    cell_style(ws.cell(row=row, column=2, value="Tổng"), bold=True)
    for index, value in enumerate([passed, failed, na, total], start=3):
        cell_style(ws.cell(row=row, column=index, value=value), bold=True, align="center")
    ws.column_dimensions["G"].width = 20
    # Unit and UI acceptance summaries with links
    row += 2
    cell_style(ws.cell(row=row, column=2, value="Các lớp kiểm thử khác"), bold=True, fill=HEADER)
    other = [("Unit / tích hợp (bước 2)", "Unit_Tests",
              f"{sum(r.get('pass') or 0 for r in unit_rows)} pass / {sum(r.get('fail') or 0 for r in unit_rows)} fail / {sum(r.get('skip') or 0 for r in unit_rows)} skip; {sum(1 for r in unit_rows if r['exit'] == 0)}/{len(unit_rows)} lệnh exit 0"),
             ("Kiểm thử giao diện được bảo trì (bước 4a)", "UI_Acceptance",
              "; ".join(f"{kind}: {sum(1 for s in suite['steps'] if s['exit'] == 0)}/{len(suite['steps'])} bước exit 0" for kind, suite in acceptance.get("suites", {}).items()) or "không có dữ liệu"),
             ("Lỗi phát hiện", "Defects", f"{failed} test case Fail, đã phân loại nguyên nhân"),
             ("Truy vết yêu cầu", "Traceability", "mục SRS → test case → kết quả; route backend → test case")]
    for label, sheet, text in other:
        row += 1
        cell_style(ws.cell(row=row, column=2, value=label))
        target = ws.cell(row=row, column=3)
        cell_style(target)
        target.value, target.hyperlink = sheet, f"#'{sheet}'!A1"
        target.font = Font(name=FONT, size=11, color="0563C1", underline="single")
        ws.merge_cells(start_row=row, start_column=4, end_row=row, end_column=12)
        cell_style(ws.cell(row=row, column=4, value=text))
    # Charts
    bar = BarChart()
    bar.type, bar.grouping, bar.overlap = "bar", "stacked", 100
    bar.title = "Kết quả theo phân hệ"
    bar.y_axis.title = "Số test case"
    bar.add_data(Reference(ws, min_col=3, max_col=5, min_row=start, max_row=end), titles_from_data=True)
    bar.set_categories(Reference(ws, min_col=2, min_row=start + 1, max_row=end))
    for series, key in zip(bar.series, ("Pass", "Fail", "N/A")):
        series.graphicalProperties.solidFill = CHART_COLORS[key]
        series.graphicalProperties.line.solidFill = CHART_COLORS[key]
    bar.height, bar.width = 9.5, 17
    bar.legend.position = "b"
    ws.add_chart(bar, f"B{row + 2}")
    pie = PieChart()
    pie.title = "Tỉ lệ tổng"
    pie.add_data(Reference(ws, min_col=3, max_col=5, min_row=end + 1), from_rows=True, titles_from_data=False)
    pie.set_categories(Reference(ws, min_col=3, max_col=5, min_row=start))
    for index, key in enumerate(("Pass", "Fail", "N/A")):
        point = DataPoint(idx=index)
        point.graphicalProperties.solidFill = CHART_COLORS[key]
        pie.series[0].dPt.append(point)
    pie.dataLabels = DataLabelList()
    pie.dataLabels.showPercent = True
    pie.height, pie.width = 9.5, 11
    ws.add_chart(pie, f"H{row + 2}")
    landscape(ws)


def build_unit_sheet(wb, rows: List[Dict[str, Any]]) -> None:
    ws = wb.create_sheet("Unit_Tests")
    headers = ["Bước", "Tầng kiểm thử", "Thư mục", "Lệnh", "Exit", "Pass", "Fail", "Skip", "Giây", "Kết quả", "Test fail", "Log"]
    body = []
    for r in rows:
        verdict = "Pass" if r["exit"] == 0 else "Fail"
        body.append([r["name"], r["layer"], r["cwd"], r["command"], r["exit"],
                     r.get("pass") if r.get("pass") is not None else "—", r.get("fail") if r.get("fail") is not None else "—",
                     r.get("skip") if r.get("skip") is not None else "—", r["seconds"], verdict, "; ".join(r["failing"]) or "—",
                     ("link", r["log_rel"], os.path.basename(r["log_rel"])) if r["log_exists"] else "không có log"])
    table(ws, 2, headers, body, [18, 30, 10, 48, 6, 8, 6, 6, 8, 9, 46, 22], result_col=9)


def build_ui_sheet(wb, acceptance: Dict[str, Any]) -> None:
    ws = wb.create_sheet("UI_Acceptance")
    headers = ["Bộ", "Bước", "Lệnh / file test", "Exit", "Pass", "Fail", "Skip", "Giây", "Kết quả", "Test fail", "Log"]
    body = []
    for kind, suite in acceptance.get("suites", {}).items():
        label = {"studio": "Studio (tác giả)", "reader": "Reader (độc giả, moderator)"}.get(kind, kind)
        for step in suite["steps"]:
            files = [part for part in step["command"] if isinstance(part, str) and ("tests/" in part or part.endswith(".ts") or part.endswith(".py"))]
            command = " ".join(os.path.basename(part) for part in files) or " ".join(str(p) for p in step["command"][-2:])
            body.append([label, step["name"], command[:400], step["exit"], step.get("pass") if step.get("pass") is not None else "—",
                         step.get("fail") if step.get("fail") is not None else "—", step.get("skip") if step.get("skip") is not None else "—",
                         round(step.get("durationMs", 0) / 1000, 1), "Pass" if step["exit"] == 0 else "Fail", "; ".join(step["failing"])[:300] or "—",
                         ("link", step["log_rel"], os.path.basename(step["log_rel"])) if step.get("log_rel") else "—"])
    last = table(ws, 2, headers, body, [22, 22, 60, 6, 7, 6, 6, 8, 9, 40, 24], result_col=8)
    row = last + 2
    cell_style(ws.cell(row=row, column=2, value="Ảnh chụp màn hình"), bold=True, fill=HEADER)
    for kind, suite in acceptance.get("suites", {}).items():
        for shot in suite["screenshots"]:
            row += 1
            cell_style(ws.cell(row=row, column=2, value=kind))
            target = ws.cell(row=row, column=3)
            cell_style(target)
            parts = shot.replace("\\", "/").split("/")
            link(target, shot, "/".join(parts[-2:]))


def build_defects(wb, defects: List[Dict[str, Any]]) -> None:
    ws = wb.create_sheet("Defects")
    headers = ["STT", "Mã test case", "Tham chiếu SRS", "Phân hệ", "Mô tả (kết quả thực tế)", "Mức độ", "Nhóm nguyên nhân", "Phân tích", "Đề xuất xử lý", "Bằng chứng"]
    body = []
    for index, d in enumerate(defects, start=1):
        body.append([index, d["id"], d["srs"], d["module"], d["actual"], d["severity"], d["cause"], d["analysis"], d["proposal"],
                     ("link", d["evidence"], os.path.basename(d["evidence"])) if d.get("evidence") else "—"])
    table(ws, 2, headers, body, [5, 11, 13, 22, 60, 10, 16, 46, 46, 24])


def build_traceability(wb, catalogue: "OrderedDict[str, Dict[str, str]]", by_case: Dict[str, List[Tuple[str, str, str]]],
                       routes: List[Dict[str, Any]], coverage: Dict[Tuple[str, str], List[str]], tests: Dict[str, str]) -> Dict[str, int]:
    ws = wb.create_sheet("Traceability")
    headers = ["Mã SRS test case", "Phân hệ SRS", "Nguồn SRS", "Kiểm tra", "Dòng trong workbook", "Kết quả"]
    body = []
    for case, info in catalogue.items():
        hits = by_case.get(case, [])
        rows = ", ".join(f"{sheet}!{test_id}" for sheet, test_id, _ in hits) or "—"
        results = sorted({result for _, _, result in hits})
        body.append([case, info["module"], info["source"], info["check"], rows, "/".join(results) if results else "Không có trong workbook"])
    last = table(ws, 2, headers, body, [14, 30, 26, 52, 30, 14], result_col=5)
    row = last + 3
    cell_style(ws.cell(row=row, column=2, value="Route backend → test case"), bold=True, fill=HEADER)
    row += 1
    route_headers = ["Method", "Đường dẫn (/api/v1)", "File route", "Test case SRS / script giao diện chạy route",
                     "Test backend gọi route (dò đường dẫn trong file test, có thể nhận dư)", "Lý do nếu chưa có test"]
    for index, header in enumerate(route_headers, start=2):
        cell_style(ws.cell(row=row, column=index, value=header), bold=True, fill=HEADER, align="center")
    stats = Counter()
    for route in routes:
        row += 1
        regex = template_regex(route["path"])
        cases = sorted({case for (method, path), ids in coverage.items() if method == route["method"] and regex.match(path) for case in ids})
        backend = [] if cases else backend_tests_for(route, tests)
        reason = "" if cases or backend else untested_reason(route["path"])
        stats["srs" if cases else "backend" if backend else "reason"] += 1
        values = [route["method"], route["path"], route["file"].replace("backend/src/modules/", ""), ", ".join(cases) or "—",
                  ", ".join(os.path.basename(b) for b in backend) or "—", reason or "—"]
        for index, value in enumerate(values, start=2):
            cell_style(ws.cell(row=row, column=index, value=value))
    ws.column_dimensions["G"].width = 46
    stats["total"] = len(routes)
    return dict(stats)
