# Đưa kết quả kiểm thử AI lần 1 lên Jira

`ai-test-lan-1-jira.csv` chứa **56 issue** của lần kiểm thử AI 1 (mã nguồn `b460c2aa`). Định dạng giống `docs/development/JIRA-2026-11-30/storycraft-test-cases-jira.csv`, tệp đã import thành công ngày 30/11. Dựng lại bằng:

```
python scripts/build_ai_jira_import.py docs/development/AI-TEST-2026-12-03 --round 1
```

## Nội dung

| Loại | Số lượng | Trạng thái | Nhãn để lọc |
|---|---|---|---|
| Task: ca kiểm thử đạt mọi lượt | 39 | Done | `result-pass` |
| Task: ca kiểm thử có lượt lỗi | 8 | In Progress | `result-fail` |
| Task: TC-AI-01..03 chưa có API | 1 | To Do | `result-n-a` |
| Bug: lỗi sản phẩm (AI-P01 High, AI-P02 High, AI-P03 Low) | 3 | To Do | `loi-san-pham` |
| Task: sửa script test cũ (AI-T01..T04) | 4 | To Do | `script-test-cu` |
| Task: môi trường (AI-E01) | 1 | To Do | `moi-truong` |

Ca kiểm thử theo lớp:

| Lớp | Nhãn | Số ca | Đạt | Lỗi |
|---|---|---|---|---|
| A: unit/integration (3 lượt) | `layer-a-unit` | 3 | 2 | 1 (A2 → AI-T01) |
| B: pipeline API (3 lượt) | `layer-b-api` | 7 | 5 | 2 (B03 → AI-T02, B07 → AI-T03) |
| B: ca độ bền (3 lượt) | `layer-b-robustness` | 12 | 11 | 1 (R11a → AI-P01) |
| C: Selenium Chrome + Edge (2 lượt mỗi trình duyệt) | `layer-c-selenium` | 8 | 7 | 1 (UI-AI-08 → AI-P02) |
| P: p1_final_acceptance (2 lượt) | `layer-p-acceptance` | 17 | 14 | 3 (web-assets, browser-review → AI-E01; ai-postgres → AI-T04) |

Mỗi ca kiểm thử có: mục tiêu, lớp, cách chạy, kết quả mong đợi, kết quả từng lượt, đánh giá, phân loại lỗi (nếu có) và đường dẫn bằng chứng. Mỗi Bug có: mô tả, bước tái hiện, đề xuất sửa và bằng chứng.

Nhãn chung: `storycraft-ai-test` (mọi lần kiểm thử AI), `ai-test-lan-1` (lần này). Nhãn tính năng: `feature-copilot`, `feature-writing-draft`, `feature-story-brain`, `feature-manuscript-import`, `feature-context-retrieval`, `author-in-control`…; nhãn mã lỗi: `ai-p01`, `ai-t02`… gắn cả vào ca kiểm thử lẫn issue lỗi để truy vết hai chiều.

## Import

1. Jira → **⚙ Settings → System → External system import → CSV** (hoặc trong dự án: **… → Import work items**).
2. Chọn tệp, mã hoá **UTF-8**, dấu phân cách `,`, chọn dự án (lần trước: KAN).
3. Ánh xạ cột: `Summary`, `Issue Type`, `Status`, `Priority`, `Description` giữ nguyên tên; các cột `Labels → Labels`.
4. Ánh xạ giá trị: `Done / In Progress / To Do` và `Task / Bug` khớp với dự án.
5. **Validate** → **Begin import**: 56 work item.

## JQL gợi ý

- Toàn bộ lần 1: `labels = ai-test-lan-1`
- Lỗi sản phẩm: `labels = ai-test-lan-1 AND issuetype = Bug ORDER BY priority DESC`
- Ca lỗi và nguyên nhân: `labels = ai-test-lan-1 AND labels = result-fail`
- Nguyên tắc tác giả quyết định: `labels = author-in-control`
- So sánh giữa các lần (khi có lần 2): `labels = storycraft-ai-test ORDER BY labels`

Khi sửa xong và chạy lại lần 2, tệp `ai-test-lan-2-jira.csv` dùng nhãn `ai-test-lan-2`; Bug của lần 1 chuyển sang Done nếu ca tương ứng đạt.
