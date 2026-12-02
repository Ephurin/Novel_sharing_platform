"""
Rebuilds features.csv, issues.csv and README.md of docs/development/AI-TEST-<date>/ from runs.csv, every
dot*/summary.json and the hand-written classification.json (failure categories). Safe to run at any time:
whatever batches have finished are reported, unfinished ones are listed as not run yet.

Usage: python scripts/build_ai_test_report.py
"""

import csv
import glob
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from typing import Dict, List

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVIDENCE = os.path.join(REPO_ROOT, "docs", "development", "AI-TEST-2026-12-03")
CATEGORIES = ["Lỗi sản phẩm", "Script test cũ", "Môi trường", "Chưa triển khai"]

FEATURES = [
    ("1", "Writing Copilot gợi ý, dự phòng, timeout (TC-AI-04, TC-AI-06)", []),
    ("2", "Trợ lý sáng tác: bản nháp tạo/chấp nhận/từ chối/bỏ qua", ["writing_", "ai_pipe_01_p1_closed_loop", "p1_contract_alignment", "p1_fe_final_contracts"]),
    ("3", "Story Brain: phân tích, đề xuất, hồ sơ, gộp/loại, sửa, khoá quan hệ, bộ nhớ", [
        "entity_", "p1_memory_entity_hitl", "p1_entity_semantics", "p1_identity_final", "identity_variants", "fragment_aliases",
        "candidate_noise", "individual_entity_rejection", "atomic_group_rejection", "c01_canon_group", "state_", "revision_",
        "close_chapter_analysis", "structured_extraction", "vi_entity_extraction", "memory_cleanup", "narrative_",
        "postgres_integration", "fewer_calls_per_chapter"]),
    ("4", "Thiết lập ban đầu, kích hoạt, sửa luật thế giới", ["setup_", "world_rule_"]),
    ("5", "Khởi tạo từ ý tưởng/dàn ý, story plans", ["idea_bootstrap_routes", "p2_", "story_plan_routes", "plan_edit", "plan_review", "writing_plan_authority"]),
    ("6", "Brainstorm", ["brainstorm_"]),
    ("7", "Nhập bản thảo và trích xuất", ["manuscript_bootstrap", "p8_", "unadapted_narrative"]),
    ("8", "Kiểm tra nhất quán (TC-AI-05)", ["author_operation_consistency", "rule_consistency", "consistency_finding_merge"]),
    ("9", "Bộ điều khiển tự động", ["autonomous_routes"]),
    ("10", "Lấy ngữ cảnh (CTX-RD-01, semantic retrieval)", ["context_", "ctx_rd_", "semantic_", "hybrid_ranker", "p65_", "p7_"]),
    ("★", "Tác giả quyết định (AI không ghi bộ nhớ khi chưa duyệt)", ["p1_memory_entity_hitl", "atomic_group_rejection", "individual_entity_rejection", "c01_canon_group"]),
    ("—", "Hạ tầng và hồi quy khác (settings, migrations, live_retest*_fixes...)", ["settings", "migrations", "app", "llm_services", "output_language_prompts", "live_retest", "live_structured_schemas"]),
]
# Suites of batches 2-4 (prefix of bo_kiem_thu) -> feature ids they exercise.
SUITE_FEATURES = {
    "B01": ["2", "3", "7"], "B02": ["2", "3", "7", "★"], "B03": ["2", "3"], "B04": ["4", "5"], "B05": ["5", "★"],
    "B06": ["9", "★"], "B07": ["10"],
    "R01": ["★", "7"], "R02": ["★", "2"], "R03": ["2"], "R04": ["7"], "R05": ["2"], "R06": ["1", "2", "3", "6"],
    "R07": ["8"], "R08": ["3"], "R09": ["2", "7"], "R10": ["1"], "R11a": ["2"], "R11b": ["2"],
    "UI-AI-01": ["2", "★"], "UI-AI-02": ["2", "★"], "UI-AI-03": ["3", "★"], "UI-AI-04": ["3"], "UI-AI-05": ["3", "★"],
    "UI-AI-06": ["3"], "UI-AI-07": ["7", "★"], "UI-AI-08": ["7"], "P": ["6", "8"],
}
# Backend AI test files (A3) by feature.
BACKEND_FEATURES = {"1": "llm-provider.test.ts", "2": "writing-drafts*, accept-draft-contract, p1-closed-loop-gateway",
                    "3": "entity-profile-gateway, entity-review-backlog, story-brain-bible.postgres", "7": "manuscript-import-contract",
                    "9": "autonomous-controller.test.ts", "★": "p1-production-persistence.postgres"}


def read_runs() -> List[Dict[str, str]]:
    path = os.path.join(EVIDENCE, "runs.csv")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def module_of(classname: str) -> str:
    return (classname or "").split(".")[-1].replace("test_", "", 1) if "." in (classname or "") else (classname or "")


def junit_by_module(path: str) -> Dict[str, Dict[str, int]]:
    result: Dict[str, Dict[str, int]] = defaultdict(lambda: {"total": 0, "failed": 0})
    for case in ET.parse(path).getroot().iter("testcase"):
        classname = case.get("classname") or ""
        module = next((part for part in classname.split(".") if part.startswith("test_")), classname).replace("test_", "", 1)
        if case.find("skipped") is not None:
            continue
        result[module]["total"] += 1
        if case.find("failure") is not None or case.find("error") is not None:
            result[module]["failed"] += 1
    return result


def feature_rows(runs: List[Dict[str, str]]) -> List[Dict[str, str]]:
    rows = []
    junits = sorted(glob.glob(os.path.join(EVIDENCE, "dot1-lop-A", "a*-r*.xml")))
    per_round: Dict[str, Dict[str, Dict[str, int]]] = defaultdict(dict)
    for path in junits:
        round_no = re.search(r"-r(\d+)\.xml$", path).group(1)
        for module, counts in junit_by_module(path).items():
            prev = per_round[round_no].get(module, {"total": 0, "failed": 0})
            per_round[round_no][module] = {"total": prev["total"] + counts["total"], "failed": prev["failed"] + counts["failed"]}
    backend = [r for r in runs if r["bo_kiem_thu"].startswith("A3")]
    for fid, title, keys in FEATURES:
        if keys and per_round:
            runs_ok = 0
            tests = 0
            for round_no, modules in per_round.items():
                matched = {m: c for m, c in modules.items() if any(m.startswith(k) or m == k for k in keys)}
                tests = sum(c["total"] for c in matched.values())
                runs_ok += int(tests > 0 and all(c["failed"] == 0 for c in matched.values()))
            n = len(per_round)
            rows.append({"tinh_nang": f"{fid}. {title}", "lop": "A", "bo_kiem_thu": "ai-service pytest (A1+A2)", "so_lan_chay": n,
                         "so_lan_dat": runs_ok, "ti_le_dat": f"{runs_ok / n:.0%}" if n else "", "so_test_moi_lan": tests,
                         "ghi_chu": "module: " + ", ".join(keys)})
        if fid in BACKEND_FEATURES and backend:
            ok = sum(r["ket_qua"] == "PASS" for r in backend)
            rows.append({"tinh_nang": f"{fid}. {title}", "lop": "A", "bo_kiem_thu": "backend (A3, cả bộ AI)", "so_lan_chay": len(backend),
                         "so_lan_dat": ok, "ti_le_dat": f"{ok / len(backend):.0%}", "so_test_moi_lan": backend[-1]["tong"],
                         "ghi_chu": "tệp: " + BACKEND_FEATURES[fid]})
    # Later batches: each suite id (B01.., R01.., C.., P..) is mapped to the features it exercises.
    by_suite: Dict[str, List[Dict[str, str]]] = defaultdict(list)
    for r in runs:
        if r["lop"] in {"B", "C", "D", "R-ca", "P"}:
            by_suite[r["bo_kiem_thu"]].append(r)
    feature_title = {fid: f"{fid}. {title}" for fid, title, _ in FEATURES}
    # p1_final: one row per feature for the whole 17-step run instead of one row per stage.
    p_total = [r for r in runs if r["lop"] == "P-tong"]
    if p_total:
        ok = sum(r["ket_qua"] == "PASS" for r in p_total)
        failed_steps = sorted({s["bo_kiem_thu"].split()[0] for s in runs if s["lop"] == "P" and s["ket_qua"] != "PASS"})
        for fid in SUITE_FEATURES["P"]:
            rows.append({"tinh_nang": feature_title[fid], "lop": "P", "bo_kiem_thu": f"p1_final_acceptance --builtin-fake (mỗi lần {p_total[-1]['dat']}/{p_total[-1]['tong']} bước)",
                         "so_lan_chay": len(p_total), "so_lan_dat": ok, "ti_le_dat": f"{ok / len(p_total):.0%}",
                         "so_test_moi_lan": p_total[-1]["tong"], "ghi_chu": "bước lỗi: " + ", ".join(failed_steps)})
    for suite, items in sorted(by_suite.items()):
        if items[0]["lop"] == "P":
            continue
        prefix = suite.split()[0]
        targets = SUITE_FEATURES.get(prefix) or SUITE_FEATURES.get(prefix[:1], [])
        ok = sum(i["ket_qua"] == "PASS" for i in items)
        for fid in targets:
            rows.append({"tinh_nang": feature_title.get(fid, fid), "lop": items[0]["lop"].replace("R-ca", "B (độ bền)"),
                         "bo_kiem_thu": suite, "so_lan_chay": len(items), "so_lan_dat": ok, "ti_le_dat": f"{ok / len(items):.0%}",
                         "so_test_moi_lan": items[-1]["tong"], "ghi_chu": ""})
    order = {feature_title[fid]: i for i, (fid, _, _) in enumerate(FEATURES)}
    rows.sort(key=lambda r: (order.get(r["tinh_nang"], 99), r["lop"], r["bo_kiem_thu"]))
    rows.append({"tinh_nang": "TC-AI-01, TC-AI-02, TC-AI-03", "lop": "—", "bo_kiem_thu": "—", "so_lan_chay": 0, "so_lan_dat": 0,
                 "ti_le_dat": "", "so_test_moi_lan": 0, "ghi_chu": "Chưa triển khai: không có API trong backend và ai-service; không viết test giả"})
    return rows


def issue_rows(runs: List[Dict[str, str]]) -> List[Dict[str, str]]:
    path = os.path.join(EVIDENCE, "classification.json")
    known = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else []
    rows = [dict(item) for item in known]
    covered = {part for item in known for part in str(item.get("khop", "")).split("|") if part}
    failures: Dict[str, List[str]] = defaultdict(list)
    for r in runs:
        if r["ket_qua"] != "PASS":
            for name in [n.strip() for n in r["ghi_chu"].split("|")[0].split(";") if n.strip()]:
                failures[f"{r['bo_kiem_thu']} :: {name}"].append(f"lần {r['lan']}")
    totals = defaultdict(int)
    for r in runs:
        totals[r["bo_kiem_thu"]] += 1
    for key, rounds in failures.items():
        if any(c and c in key for c in covered):
            continue
        suite = key.split(" :: ")[0]
        rows.append({"ma": "", "lop": suite[:2], "ca_kiem": key, "nhom": "CHƯA PHÂN LOẠI",
                     "flaky": "có" if len(rounds) < totals[suite] else "không", "so_lan_loi": f"{len(rounds)}/{totals[suite]} ({', '.join(rounds)})",
                     "mo_ta": "", "tai_hien": "", "de_xuat": "", "bang_chung": ""})
    return rows


def write_csv(name: str, rows: List[Dict[str, str]], fields: List[str]) -> None:
    with open(os.path.join(EVIDENCE, name), "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in fields})


def main() -> int:
    os.makedirs(EVIDENCE, exist_ok=True)
    runs = read_runs()
    features = feature_rows(runs)
    issues = issue_rows(runs)
    write_csv("features.csv", features, ["tinh_nang", "lop", "bo_kiem_thu", "so_lan_chay", "so_lan_dat", "ti_le_dat", "so_test_moi_lan", "ghi_chu"])
    write_csv("issues.csv", issues, ["ma", "lop", "ca_kiem", "nhom", "flaky", "so_lan_loi", "mo_ta", "tai_hien", "de_xuat", "bang_chung"])
    summaries = {os.path.basename(os.path.dirname(p)): json.load(open(p, encoding="utf-8"))
                 for p in sorted(glob.glob(os.path.join(EVIDENCE, "dot*", "summary.json")))}
    notes_path = os.path.join(EVIDENCE, "notes.md")
    notes = open(notes_path, encoding="utf-8").read() if os.path.exists(notes_path) else ""
    lines = ["# Kiểm thử lặp lại các tính năng AI (2026-12-03)", ""]
    shas = {s["source"]["sha"] for s in summaries.values()}
    lines += [f"- Mã nguồn được kiểm: `{', '.join(sorted(shas)) or 'chưa có đợt nào'}` (git worktree tách rời tại origin/main, ngoài checkout dùng chung)",
              "- Mọi lần chạy có ghi dữ liệu dùng DB tạm `ephurin_test_*`, xoá khi xong; wrapper dừng nếu bất kỳ biến DB nào trỏ ra ngoài tiền tố này.",
              "- Fingerprint DB dùng chung `ephurin`: mọi schema (public, narrative) và MongoDB, đo trước và sau từng đợt.", ""]
    lines += ["## Trạng thái các đợt", "",
              "Cột \"Bộ đạt\" tính theo cả bộ (một bộ có một ca lỗi là FAIL); cột \"Ca đạt\" tính theo từng ca/test (lớp A: số test pytest/node).", "",
              "| Đợt | Số lần chạy bộ | Bộ đạt | Ca đạt | Fingerprint trước → sau | Thay đổi | DB tạm còn sót |", "|---|---|---|---|---|---|---|"]
    for name in ["dot1-lop-A", "dot2-lop-B", "dot3-lop-C", "dot4-p1-final"]:
        s = summaries.get(name)
        if not s:
            lines.append(f"| {name} | chưa chạy | | | | | |")
            continue
        ok = sum(r["ket_qua"] == "PASS" for r in s["results"])
        dot_runs = [r for r in runs if r["dot"] == name]
        if name == "dot1-lop-A":
            case_ok, case_total = sum(int(r["dat"]) for r in dot_runs), sum(int(r["dat"]) + int(r["loi"]) for r in dot_runs)
        else:
            cases = [r for r in dot_runs if r["lop"] in ("R-ca", "C", "P") or (r["lop"] == "B")]
            case_ok, case_total = sum(r["ket_qua"] == "PASS" for r in cases), len(cases)
        lines.append(f"| {name} | {len(s['results'])} | {ok}/{len(s['results'])} | {case_ok}/{case_total} ({case_ok / max(case_total, 1):.1%}) | "
                     f"`{s['shared_fingerprint_before'][:16]}` → `{s['shared_fingerprint_after'][:16]}` | "
                     f"{'không' if not s['shared_changes'] else ', '.join(s['shared_changes'])} | {', '.join(s['leftover_ephurin_test_databases']) or 'không'} |")
    lines += ["| Lớp D (Gemini thật) | chưa chạy | | | | | |",
              "", "Lớp D chưa chạy: chưa có tệp `.env.demo` chứa khoá Gemini (điều kiện của yêu cầu)."]
    lines += ["", "## Ma trận tính năng × lớp kiểm thử", "",
              "| Tính năng | Lớp | Bộ kiểm thử | Số lần chạy | Số lần đạt | Tỉ lệ đạt |", "|---|---|---|---|---|---|"]
    for f in features:
        lines.append(f"| {f['tinh_nang']} | {f['lop']} | {f['bo_kiem_thu']} | {f['so_lan_chay']} | {f['so_lan_dat']} | {f['ti_le_dat']} |")
    flaky = []
    by_case: Dict[str, List[str]] = defaultdict(list)
    for r in runs:
        if r["lop"] not in ("R", "C-tong", "P-tong"):
            by_case[r["bo_kiem_thu"]].append(r["ket_qua"])
    for name, results in by_case.items():
        if "PASS" in results and any(x != "PASS" for x in results):
            flaky.append(f"- {name}: {results.count('PASS')}/{len(results)} lần đạt")
    lines += ["", "## Ca không ổn định (flaky)", "", *(flaky or ["Không có ca nào lúc đạt lúc lỗi qua các lần chạy chính thức "
                                                                "(mọi lỗi đều lặp lại ở mọi lần chạy, xem mục Lỗi)."])]
    lines += ["", "## Từng lần chạy", "", "| Đợt | Bộ kiểm thử | Lần | Đạt/Tổng | Lỗi | Bỏ qua | Kết quả | Thời gian |", "|---|---|---|---|---|---|---|---|"]
    for r in runs:
        counts = f"{r['dat']}/{r['tong']}"
        if r["ket_qua"] != "PASS" and r["loi"] == "0":
            counts = f"{r['dat']} bước đạt rồi dừng ({r['ghi_chu'].split('|')[0].strip()})"
        lines.append(f"| {r['dot']} | {r['bo_kiem_thu']} | {r['lan']} | {counts} | {r['loi']} | {r['bo_qua']} | {r['ket_qua']} | {r['thoi_gian_s']}s |")
    lines += ["", "## Lỗi và ca không ổn định", ""]
    if issues:
        counts = {c: sum(i.get("nhom") == c for i in issues) for c in CATEGORIES + ["CHƯA PHÂN LOẠI"]}
        lines.append("Số mục theo nhóm: " + ", ".join(f"{c} {n}" for c, n in counts.items() if n or c != "CHƯA PHÂN LOẠI") + ".")
        lines += ["", "| Mã | Nhóm | Ca | Flaky | Số lần lỗi | Mô tả |", "|---|---|---|---|---|---|"]
        for i in issues:
            lines.append(f"| {i.get('ma','')} | {i.get('nhom','')} | {i.get('ca_kiem','')} | {i.get('flaky','')} | {i.get('so_lan_loi','')} | {i.get('mo_ta','')} |")
        lines += ["", "### Bước tái hiện, đề xuất và bằng chứng", ""]
        for i in issues:
            if not i.get("tai_hien") and not i.get("de_xuat"):
                continue
            lines += [f"**{i.get('ma','')} ({i.get('nhom','')})**", "",
                      f"- Tái hiện: {i.get('tai_hien') or '—'}", f"- Đề xuất: {i.get('de_xuat') or '—'}",
                      f"- Bằng chứng: {i.get('bang_chung') or '—'}", ""]
    else:
        lines.append("Chưa có lỗi nào.")
    lines += ["", "## Ghi chú, phần chưa kiểm được", "", notes or "(xem notes.md)", "",
              "## Tệp", "", "- `runs.csv`: mỗi lần chạy một dòng.", "- `features.csv`: tính năng × lớp × số lần chạy × tỉ lệ đạt.",
              "- `issues.csv`: lỗi đã phân loại (Lỗi sản phẩm / Script test cũ / Môi trường / Chưa triển khai).",
              "- `dot*/`: log, JUnit XML, `summary.json` (SHA, fingerprint, DB tạm)."]
    with open(os.path.join(EVIDENCE, "README.md"), "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    print(f"report: {len(runs)} runs, {len(features)} feature rows, {len(issues)} issue rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
