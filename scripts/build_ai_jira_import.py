"""
Builds the Jira CSV import of one AI test campaign round (docs/development/AI-TEST-<date>/jira/).

Same CSV shape as docs/development/JIRA-2026-11-30/storycraft-test-cases-jira.csv (imported without errors on
2026-11-30): Summary, Issue Type, Status, Priority, Description, then repeated Labels columns; UTF-8 with BOM.

- one Task per test case (runs.csv grouped by case; Chrome and Edge of one Selenium case are one Task):
  every run passed -> Done, a run failed -> In Progress, not implemented -> To Do;
- one Bug per product defect, one Task per outdated test script / environment item (issues.csv), status To Do.

Usage: python scripts/build_ai_jira_import.py [docs/development/AI-TEST-2026-12-03] [--round 1]
"""

import argparse
import csv
import os
import re
from collections import OrderedDict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

LAYER = {"A": ("Lớp A: unit/integration", "layer-a-unit"), "B": ("Lớp B: pipeline API", "layer-b-api"),
         "R": ("Lớp B: ca độ bền", "layer-b-robustness"), "C": ("Lớp C: Selenium (Chrome, Edge)", "layer-c-selenium"),
         "P": ("Lớp P: p1_final_acceptance", "layer-p-acceptance")}
FEATURE_LABEL = {"1": "feature-copilot", "2": "feature-writing-draft", "3": "feature-story-brain", "4": "feature-setup",
                 "5": "feature-idea-outline", "6": "feature-brainstorm", "7": "feature-manuscript-import",
                 "8": "feature-consistency", "9": "feature-autonomous", "10": "feature-context-retrieval",
                 "★": "author-in-control", "—": "feature-infrastructure"}
# Test case -> classified issue (issues.csv "ma"), from the "ca_kiem" column of issues.csv.
CASE_ISSUES = {"A2": ["AI-T01"], "B03": ["AI-T02"], "B07": ["AI-T03"], "R11a": ["AI-P01"], "UI-AI-08": ["AI-P02"],
               "UI-AI-07": ["AI-P03"], "P-web-assets": ["AI-E01"], "P-browser-review": ["AI-E01"],
               "P-ai-postgres": ["AI-T04"], "TC-AI-01..03": ["AI-N01"]}
HOW = {"A": "Chạy pytest/node trong môi trường tạm (DB ephurin_test_*), 3 lượt.",
       "B": "Chạy script pipeline của nhóm nguyên bản trên bộ máy tạm (backend + ai-service, LLM giả), 3 lượt.",
       "R": "scripts/ai_robustness.py trên bộ máy tạm; lỗi LLM giả lập bằng scripts/ai_fake_llm_stub.py (503, treo, tắt), 3 lượt.",
       "C": "tests/selenium/test_ai_studio.py --ai-stack, thao tác hoàn toàn qua giao diện, đối chiếu DB tạm; Chrome và Edge, mỗi trình duyệt 2 lượt.",
       "P": "scripts/p1_final_acceptance.py --builtin-fake theo thứ tự REPRODUCE.md, 2 lượt, xoá container/volume sau mỗi lượt."}
CATEGORY_LABEL = {"Lỗi sản phẩm": "loi-san-pham", "Script test cũ": "script-test-cu", "Môi trường": "moi-truong",
                  "Chưa triển khai": "chua-trien-khai"}
BUG_PRIORITY = {"AI-P01": "High", "AI-P02": "High", "AI-P03": "Low"}
TITLE = {"AI-P01": "LLM lỗi (503/treo/tắt) nhưng ai-service trả câu giữ chỗ như bản nháp AI, tác giả vẫn bấm Chấp nhận được",
         "AI-P02": "Nhập bản thảo nối tiếp vào truyện đã có Story Brain lỗi giữa chừng, dữ liệu dở dang, thông báo tiếng Anh",
         "AI-P03": "Sau khi nhập bản thảo, nút Kích hoạt Story Brain bật dù máy chủ còn đề xuất chờ duyệt (409)",
         "AI-T01": "Sửa test_entity_profile_remediation theo lớp kiểm quyền writing_authority_snapshot",
         "AI-T02": "Sửa run_ai_pipe_01b: gửi expectedVersion khi lưu chương (428 DRAFT_VERSION_REQUIRED)",
         "AI-T03": "Sửa verify_ctx_rd_01_live_acceptance: tạo bản ghi nền tảng thuộc tác giả trước khi sinh",
         "AI-T04": "Sửa thứ tự p1_final: ai-postgres chạy trước khi DB hồi quy được migrate",
         "AI-E01": "Fixture p1_final kích hoạt baseline bị 409 khi chạy với --builtin-fake"}


def case_code(name: str) -> str:
    m = re.match(r"(UI-AI-\d+|P-[\w-]+|R\d+[ab]?|B\d+|A\d|P|C|R)\b", name.strip())
    return m.group(1) if m else name.split()[0]


def layer_of(code: str) -> str:
    if code.startswith("UI-AI") or code == "C":
        return "C"
    if code.startswith("P"):
        return "P"
    if re.match(r"R\d", code) or code == "R":
        return "R"
    return code[0]


def feature_map(features_csv: str) -> dict:
    """case code -> list of feature labels, from features.csv (tinh_nang x bo_kiem_thu)."""
    out: dict = {}
    for row in csv.DictReader(open(features_csv, encoding="utf-8-sig")):
        num = row["tinh_nang"].split(".")[0].strip()
        label = FEATURE_LABEL.get(num)
        if not label:
            continue
        suite = row["bo_kiem_thu"]
        codes = re.findall(r"\b(A\d|B\d+|R\d+[ab]?|UI-AI-\d+)\b", suite)
        if suite.startswith("p1_final"):
            codes = ["P"]
        for code in codes:
            out.setdefault(code, [])
            if label not in out[code]:
                out[code].append(label)
    return out


def short(text: str, limit: int = 700) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def build(folder: str, round_no: int) -> tuple[list, dict]:
    rel = os.path.relpath(folder, ROOT).replace("\\", "/")
    runs = list(csv.DictReader(open(os.path.join(folder, "runs.csv"), encoding="utf-8-sig")))
    issues = {r["ma"]: r for r in csv.DictReader(open(os.path.join(folder, "issues.csv"), encoding="utf-8-sig"))}
    features = feature_map(os.path.join(folder, "features.csv"))
    sha = ""
    readme = open(os.path.join(folder, "README.md"), encoding="utf-8").read()
    m = re.search(r"`([0-9a-f]{40})`", readme)
    if m:
        sha = m.group(1)
    common = ["storycraft-ai-test", f"ai-test-lan-{round_no}"]

    # Group runs per case; aggregate suite rows ("R  ca độ bền", "C Selenium AI (...)", "P p1_final...") are skipped:
    # their leaf cases carry the result.
    cases: "OrderedDict[str, dict]" = OrderedDict()
    for r in runs:
        name = r["bo_kiem_thu"].strip()
        code = case_code(name)
        if code in ("R", "C", "P") and not code.startswith("P-"):
            continue
        title = re.sub(r"\s*\((chrome|edge)\)\s*$", "", name)
        title = title[len(code):].strip() if title.startswith(code) else title
        browser = re.search(r"\((chrome|edge)\)\s*$", name)
        c = cases.setdefault(code, {"title": title, "runs": [], "evidence": [], "notes": []})
        c["runs"].append({**r, "browser": browser.group(1).capitalize() if browser else ""})
        if r["bang_chung"] and r["bang_chung"] not in c["evidence"]:
            c["evidence"].append(r["bang_chung"])
        if r["ghi_chu"] and len(c["notes"]) < 1:
            c["notes"].append(r["ghi_chu"])

    rows = []
    for code, c in cases.items():
        layer = layer_of(code)
        passed = all(r["ket_qua"] == "PASS" for r in c["runs"])
        n_ok = sum(r["ket_qua"] == "PASS" for r in c["runs"])
        linked = CASE_ISSUES.get(code, [])
        lines = [f"Mục tiêu: {c['title']}", "", f"Lớp kiểm thử: {LAYER[layer][0]}", "",
                 f"Cách chạy: {HOW[layer]}", "",
                 "Kết quả mong đợi: đạt ở mọi lượt chạy; với ca của tác giả: AI không ghi vào chương hoặc bộ nhớ chính thức khi tác giả chưa duyệt.", "",
                 f"Kết quả thực tế (lần kiểm thử AI {round_no}, mã nguồn {sha[:8] or '?'}): đạt {n_ok}/{len(c['runs'])} lượt."]
        for r in c["runs"]:
            where = f" {r['browser']}" if r["browser"] else ""
            lines.append(f"- Lượt {r['lan']}{where}: {r['dat']}/{r['tong']} đạt, {r['loi'] or 0} lỗi, "
                         f"{r['bo_qua'] or 0} bỏ qua, {r['thoi_gian_s']} giây → {r['ket_qua']}")
        if c["notes"]:
            lines += ["", f"Ghi chú: {short(c['notes'][0])}"]
        lines += ["", f"Đánh giá: {'Pass' if passed else 'Fail'}"]
        for ma in linked:
            issue = issues.get(ma)
            if issue:
                lines += ["", f"Phân loại: {ma} ({issue['nhom']}). {short(issue['mo_ta'], 400)}"]
        lines += ["", "Bằng chứng: " + "; ".join(f"{rel}/{e}" for e in c["evidence"][:4]) + f" (chi tiết: {rel}/README.md)"]
        labels = common + [LAYER[layer][1], "result-pass" if passed else "result-fail"]
        labels += features.get(code, features.get("P", []) if layer == "P" else [])
        labels += [ma.lower() for ma in linked]
        if layer == "C":
            labels.append("selenium-chrome-edge")
        if not passed and linked:
            cat = issues.get(linked[0], {}).get("nhom")
            if cat in CATEGORY_LABEL:
                labels.append(CATEGORY_LABEL[cat])
        rows.append({"Summary": f"[AI-L{round_no}][{code}] {c['title']}", "Issue Type": "Task",
                     "Status": "Done" if passed else "In Progress", "Priority": "Medium",
                     "Description": "\n".join(lines), "Labels": labels})

    # Not implemented cases (no API): one Task, To Do.
    n01 = issues.get("AI-N01")
    if n01:
        rows.append({"Summary": f"[AI-L{round_no}][TC-AI-01..03] Ca kiểm thử AI chưa có API (chưa triển khai)",
                     "Issue Type": "Task", "Status": "To Do", "Priority": "Low",
                     "Description": "\n".join([f"Mục tiêu: {n01['ca_kiem']}", "", f"Đánh giá: N/A. {n01['mo_ta']}", "",
                                               f"Đề xuất: {n01['de_xuat']}", "", f"Bằng chứng: {rel}/features.csv"]),
                     "Labels": common + ["result-n-a", "chua-trien-khai", "ai-n01"]})

    # Defects and follow-up items.
    for ma, issue in issues.items():
        if ma == "AI-N01":
            continue
        cat = issue["nhom"]
        is_bug = cat == "Lỗi sản phẩm"
        desc = [f"Mã: {ma} · Nhóm: {cat} · Lớp: {issue['lop']}", "", f"Ca kiểm thử: {issue['ca_kiem']}", "",
                f"Số lần lỗi: {issue['so_lan_loi']} · Không ổn định (flaky): {issue['flaky']}", "",
                f"Mô tả: {issue['mo_ta']}", "", f"Bước tái hiện: {issue['tai_hien']}", "",
                f"Đề xuất sửa: {issue['de_xuat']}", "", f"Bằng chứng: {rel}/{issue['bang_chung'].split(';')[0].strip()} "
                f"(đầy đủ: {rel}/README.md mục Lỗi)", "",
                f"Phát hiện ở lần kiểm thử AI {round_no}, mã nguồn {sha[:8] or '?'}."]
        rows.append({"Summary": f"[{ma}] {TITLE.get(ma, short(issue['ca_kiem'], 120))}",
                     "Issue Type": "Bug" if is_bug else "Task", "Status": "To Do",
                     "Priority": BUG_PRIORITY.get(ma, "Medium"), "Description": "\n".join(desc),
                     "Labels": common + [CATEGORY_LABEL.get(cat, "khac"), ma.lower(),
                                         "bug" if is_bug else "follow-up"]})
    stats = {"tasks": sum(r["Issue Type"] == "Task" for r in rows), "bugs": sum(r["Issue Type"] == "Bug" for r in rows),
             "done": sum(r["Status"] == "Done" for r in rows), "in_progress": sum(r["Status"] == "In Progress" for r in rows),
             "todo": sum(r["Status"] == "To Do" for r in rows), "total": len(rows)}
    return rows, stats


def write(rows: list, path: str) -> None:
    width = max(len(r["Labels"]) for r in rows)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as handle:
        w = csv.writer(handle)
        w.writerow(["Summary", "Issue Type", "Status", "Priority", "Description"] + ["Labels"] * width)
        for r in rows:
            w.writerow([r["Summary"], r["Issue Type"], r["Status"], r["Priority"], r["Description"]]
                       + r["Labels"] + [""] * (width - len(r["Labels"])))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", nargs="?", default=os.path.join(ROOT, "docs", "development", "AI-TEST-2026-12-03"))
    parser.add_argument("--round", type=int, default=1)
    args = parser.parse_args()
    folder = os.path.abspath(args.folder)
    rows, stats = build(folder, args.round)
    out = os.path.join(folder, "jira", f"ai-test-lan-{args.round}-jira.csv")
    write(rows, out)
    print(os.path.relpath(out, ROOT), stats)
