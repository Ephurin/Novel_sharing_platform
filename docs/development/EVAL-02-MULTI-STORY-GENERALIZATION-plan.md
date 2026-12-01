# EVAL-02 — Multi-Story Generalization (bản phác thảo)

> **Trạng thái:** DRAFT — chưa chạy, chưa chốt ngưỡng.
> **Tiền đề:** [EVAL-01-FINAL-CLOSURE.md](EVAL-01-FINAL-CLOSURE.md), [EVALUATION-PILOT-RUNBOOK.md](EVALUATION-PILOT-RUNBOOK.md)
> **Production behavior:** UNCHANGED. Kế hoạch này chỉ đo, không đổi kiến trúc.

## 1. Vì sao cần EVAL-02

Toàn bộ bằng chứng chất lượng hiện có (EVAL-01 → EVAL-01O) đến từ **một truyện duy nhất**:
`aethelgard-soul-mortal-blade-61ch` (61 chương, 216 canonical memories, 40 retrieval queries).

Bản thân EVAL-01 đã ghi rõ giới hạn này:

- "hybrid-v1 useful without temporal harm? **YES on evaluated corpus.**"
- "Do not tune these weights on the same calibration set and then report the result as unbiased generalization quality."
- Balanced scope-first + minimum fitting tier được chọn sau nhiều vòng đo (EVAL-01B → 01O) trên cùng corpus.

Vì vậy câu hỏi phản biện tất yếu là: *kết quả có còn đúng trên truyện khác không, hay chỉ đúng với Aethelgard?*
EVAL-02 trả lời câu hỏi đó với chi phí vừa phải: **5 truyện mới, khoảng 125 retrieval query, khoảng 40 generation case**, có **1 truyện giữ kín (sealed holdout)**.

## 2. Giả thuyết cần kiểm chứng

Tất cả đều đo trên **contract đã đóng băng**, không tinh chỉnh lại.

| ID | Giả thuyết | Loại cổng |
|---|---|---|
| H1 | Retrieval của hybrid-v1 trên truyện mới đạt mức dùng được (Recall@10, nDCG@10 không sụt mạnh so với Aethelgard) | ngưỡng |
| H2 | hybrid-v1 ≥ semantic-only trên phần lớn truyện, với trọng số `0.75/0.03/0.08/0.10/0.04` giữ nguyên | nhất quán về dấu |
| H3 | Temporal safety: **0** future memory lọt qua retrieval cuối, trên mọi truyện | cổng cứng |
| H4 | Balanced scope-first + minimum fitting tier vẫn fit và giữ đủ protected artifacts (semantic, recent, rules) | cổng cứng + ngưỡng |
| H5 | Chất lượng generation không có regression hệ thống trên truyện mới (blind review) | ngưỡng |
| H6 | Latency và prompt size tăng có kiểm soát theo độ dài truyện (20 → 100+ chương) | báo cáo, không phải cổng |

## 3. Ma trận corpus

Mục tiêu là **đa dạng về cấu trúc**, không phải số lượng. Mỗi truyện phải đẩy ít nhất một trục mà Aethelgard chưa phủ.

| Slot | Vai trò | Thể loại | Độ dài | Ngôn ngữ | Ngôi kể | Thử thách chính |
|---|---|---|---|---|---|---|
| S0 | Calibration (đã có) | Fantasy | 61 ch | EN | 3rd | Baseline EVAL-01 |
| S1 | Dev-generalization | Trinh thám / bí ẩn | ~25 ch | EN | 1st | Manh mối cài sớm, lời khai mâu thuẫn, nhân vật nói dối (source-status) |
| S2 | Dev-generalization | Đô thị / gia đình đa thế hệ | ~40 ch | VI | 3rd | Tên tiếng Việt, xưng hô thay đổi theo quan hệ, đông nhân vật |
| S3 | Dev-generalization | Phiêu lưu nhiều tuyến | 100+ ch | EN | 3rd luân phiên | Tuyến song song, hồi tưởng, phi tuyến tính; áp lực context budget |
| S4 | **Sealed holdout** | Thể loại khác S0–S3 (ví dụ ngôn tình, khoa học viễn tưởng) | ~50 ch | VI hoặc EN | tự chọn | Một lần chạy duy nhất, không tinh chỉnh sau khi xem kết quả |
| S5 | Realism check | Truyện public domain (không tổng hợp) | ~15–30 ch | VI hoặc EN | tự nhiên | Văn phong thật, không "sạch" như truyện tổng hợp |

### 3.1 Nguồn truyện

- **S1–S4: truyện tổng hợp có "story bible" dựng trước.** Mỗi sự thật được cài vào truyện có sẵn: chương xuất hiện, chương bị thay thế hoặc bác bỏ, các nhân vật liên quan. Gold labels gần như sinh ra tự động từ bible, sau đó người kiểm tra lại khoảng 20%. Đây là cách duy nhất để có khoảng 125 query mà không phải gán nhãn thủ công như 7 batch của Aethelgard.
- **Dùng model khác để viết truyện** so với model được đánh giá (`gemini-3.5-flash-lite`), để giảm thiên lệch kiểu "model tự đọc văn của chính nó".
- **S5: truyện public domain** (cần xác minh giấy phép trước khi dùng). Lưu ý rủi ro *contamination*: truyện kinh điển có thể nằm trong dữ liệu huấn luyện, nên model có thể trả lời bằng trí nhớ thay vì retrieval. Cách giảm thiểu: đổi tên nhân vật và địa danh, và **không** dùng S5 cho future-leakage traps.
- Không dùng truyện có bản quyền lấy từ web.

### 3.2 Ứng viên S5 (public domain)

S2 đã là truyện tiếng Việt tổng hợp, nên S5 nên là **văn xuôi tiếng Việt thật**. Như vậy sẽ có một cặp đối chứng: tiếng Việt tổng hợp và tiếng Việt tự nhiên.

Theo Luật SHTT Việt Nam, quyền tài sản đối với tác phẩm văn học được bảo hộ đến hết 50 năm sau năm tác giả mất. **Phải xác minh lại** tình trạng của từng tác phẩm và nguồn văn bản cụ thể trước khi dùng. Lưu ý thêm: bản biên tập, chú thích hay bản dịch hiện đại có thể có bản quyền riêng.

| Ứng viên | Tác giả (năm mất) | Ưu điểm | Rủi ro contamination |
|---|---|---|---|
| Một tiểu thuyết ít nổi tiếng của Hồ Biểu Chánh | Hồ Biểu Chánh (1958) | Cốt truyện dài, đông nhân vật, nhiều biến cố gia đình, ít xuất hiện trong dữ liệu huấn luyện | Thấp |
| *Tắt đèn* | Ngô Tất Tố (1954) | Ngắn, tuyến tính, dễ gán nhãn | Cao: có trong sách giáo khoa |
| *Số đỏ* | Vũ Trọng Phụng (1939) | Nhiều nhân vật, châm biếm, quan hệ thay đổi liên tục | Cao: tác phẩm rất nổi tiếng |

**ĐÃ CHỐT (2026-12-01): S5 lấy một tiểu thuyết của Hồ Biểu Chánh.** Vẫn đổi tên thực thể như quy tắc ở mục 3.1. S5 được gán nhãn thủ công hoàn toàn, nên giới hạn khoảng 15–30 chương đầu nếu tác phẩm dài hơn.

Tiêu chí chọn tác phẩm cụ thể (còn mở):

- **Không chọn tác phẩm phóng tác từ tiểu thuyết phương Tây.** Ví dụ *Ngọn cỏ gió đùa* (phỏng theo *Những người khốn khổ*) và *Chúa tàu Kim Quy* (phỏng theo *Bá tước Monte Cristo*). Model có thể suy cốt truyện từ bản gốc nổi tiếng, tức là contamination gián tiếp.
- **Tránh các tác phẩm đã chuyển thể phim hoặc truyền hình nổi tiếng**, vì tóm tắt của chúng phổ biến trên mạng.
- **Ưu tiên truyện có nhiều nhân vật và quan hệ biến đổi** (gia đình, hôn nhân, nợ nần, kiện tụng), để có đủ query loại `relationship_history` và `temporal_supersession`.
- **Có nguồn văn bản sạch, ghi rõ xuất xứ.** Lưu `source_sha256` vào `story_manifest.json` giống Frozen_v1.
- **Kiểm tra contamination trước khi chốt:** hỏi model 5 câu về tình tiết giữa truyện mà không đưa context. Nếu model trả lời đúng từ 2 câu trở lên, đổi tác phẩm khác.

## 4. Bộ câu hỏi cho mỗi truyện

Giữ nguyên taxonomy archetype của `.data/Frozen_v1` để so sánh được với Aethelgard.

### 4.1 Retrieval queries: 25 mỗi truyện (S1–S5 = 125)

| Nhóm archetype | Số lượng | Ghi chú |
|---|---:|---|
| `setup_payoff`, `old_but_important` | 4 | Memory cách query hơn 10 chương |
| `relationship_history`, `temporal_supersession` | 5 | Trạng thái quan hệ đã đổi, bản cũ phải xếp hạng thấp hơn |
| `multiple_memory_reasoning` | 4 | Cần từ 2 memory trở lên |
| `world_rule`, `location_history` | 3 | |
| `low_lexical_overlap_semantic_relation` | 3 | Diễn đạt khác hẳn văn bản gốc |
| `future_leakage_trap`, `temporal_replay_hard_negative` | 4 | Gold có grade `-1`; **bắt buộc** cho S1–S4 |
| `recent_but_irrelevant_vs_old_but_important` | 2 | |

Mỗi query giữ đúng schema Frozen_v1: `query_id`, `chapter_cutoff`, `query_type`, `difficulty`, `labels[]` với grade `3/2/1/0/-1`. Memory không được liệt kê là **unjudged**, không mặc định là không liên quan.

Với S2 (tiếng Việt), thêm 5 query tiếng Anh hỏi về nội dung tiếng Việt, đóng vai cross-lingual diagnostic như 10 query VI của Frozen_v1.

### 4.2 Generation cases: 8 mỗi truyện (S1–S5 = 40)

- Chọn từ retrieval queries, ưu tiên các archetype khó nhất theo EVAL-01: repeated/conflicting chronology, source-status supersession, multi-memory chronology.
- Mỗi case chạy **3 lần** (temperature 0.2) để đo độ dao động.
- Rubric dùng đúng các trường `quality_evaluation` đã có: `canonical_factual_consistency`, `character_consistency`, `relationship_consistency`, `future_leakage_detected`, `unsupported_facts_introduced`, `context_adherence`, `long_range_continuity`.
- Harness **không tự chấm điểm** (giữ nguyên quy tắc EVAL-01). Chấm điểm do reviewer độc lập (Astra hoặc người) làm theo quy trình blind.

## 5. Chỉ số và ngưỡng (chốt trước khi chạy)

> Ngưỡng dưới đây là **đề xuất**. Phải commit bản chốt (pre-registration) **trước** lần capture đầu tiên. Không được sửa ngưỡng sau khi đã thấy kết quả.

| Giả thuyết | Chỉ số | Ngưỡng đề xuất |
|---|---|---|
| H1 | Recall@10, MRR, nDCG@10 mỗi truyện và gộp (pooled), có 95% bootstrap CI | Pooled hybrid Recall@10 ≥ 0.60 (Aethelgard: 0.739); không truyện nào < 0.50 |
| H2 | Δ(hybrid − semantic) mỗi truyện, paired bootstrap | Δ ≥ 0 trên ít nhất 4/5 truyện; pooled Δ có CI không hoàn toàn âm |
| H3 | Số future/stale/wrong-version candidate lọt qua retrieval cuối | **= 0** trên mọi truyện (cổng cứng) |
| H4 | Tỷ lệ fit theo tier, protected overflow, giữ semantic/recent/rules | Protected overflow **= 0**; mọi trường hợp >24k phải ra trạng thái `unresolved/compression-bound` rõ ràng |
| H5 | Blind A/B: candidate vs control, cùng cách ánh xạ như EVAL-01O | Không có regression hệ thống: control thắng ≤ 20% số case, và không archetype nào control thắng ở cả 3 lần chạy |
| H6 | p50/p95 latency, prompt chars, Story Brain estimate theo độ dài truyện | Chỉ báo cáo |

**Về cỡ mẫu:** 25 query mỗi truyện là **nhỏ** (CI khoảng ±15–18%), nên kết quả từng truyện chỉ dùng để kiểm tra *tính nhất quán về chiều hướng*. Con số tiêu đề lấy từ pooled n=125 (CI khoảng ±8%). Bản kế hoạch này không nhằm phát hiện chênh lệch dưới 5 điểm phần trăm giữa hai biến thể; việc đó cần cỡ mẫu lớn hơn nhiều.

## 6. Quy trình sealed cho S4

Theo đúng khuôn EVAL-01O:

1. Dựng corpus và gold của S4, commit **SHA256** của file gold vào repo. File gold thật để trong `.eval-private/` và không commit.
2. Mọi quyết định (code, ngưỡng, policy) phải được đóng băng **trước** khi chạy S4. Ghi commit SHA.
3. `dry-run` → `capture` (một lần) → reviewer chấm blind (`reviewer-blind.json`, `ASTRA-BLIND-REVIEW.md`) → `reveal` (0 provider call, xác minh sealed SHA256) → ánh xạ kết quả.
4. Sau khi reveal: **không** sửa gì rồi chạy lại S4. Nếu S4 lộ ra lỗi, ghi nhận lỗi đó. Muốn sửa thì mở vòng eval mới với một holdout mới.

## 7. Các giai đoạn

| Giai đoạn | Nội dung | Đầu ra | Ghi chú công sức |
|---|---|---|---|
| EVAL-02A | Story bible + viết truyện S1–S4, chọn và chuẩn hóa S5 | `.data/Frozen_v2/<story_id>/story_manifest.json` + bản thảo | Phần tốn công nhất |
| EVAL-02B | Sinh gold từ bible, người kiểm tra 20%, đóng băng | `memory_chunks_canonical.json`, `core_gold_queries.json`, … cho mỗi truyện, kèm SHA256 | Gán nhãn S5 thủ công hoàn toàn |
| EVAL-02C | Ingestion / materialization trên Docker + pgvector | `materialization.txt`, `corpus-inventory.json` mỗi truyện | Dùng lại pipeline EVAL-01 |
| EVAL-02D | Retrieval eval S1–S3, S5 | `retrieval-metrics.json`, `future-leak-audit.json` | Không gọi LLM sinh văn bản; rẻ |
| EVAL-02E | Context packing eval | `context-packing.json` | Offline, deterministic |
| EVAL-02F | Live generation + blind review S1–S3, S5 | `raw-generations.json`, `reviewer-blind.json` | 32 case × 3 lần × 2 nhánh = 192 lời gọi |
| EVAL-02G | Sealed holdout S4 (retrieval + packing + generation) | Như trên + `reveal-verification.json` | 8 × 3 × 2 = 48 lời gọi |
| EVAL-02H | Closure | `EVAL-02-FINAL-CLOSURE.md` trả lời H1–H6 | |

Bố cục thư mục kết quả mô phỏng `EVAL-01-AETHELGARD-RUNTIME-BASELINE/`, mỗi truyện một thư mục con:

```text
docs/development/EVAL-02-MULTI-STORY-GENERALIZATION/
  S1-<story_id>/  summary.md  retrieval-metrics.json  future-leak-audit.json  context-packing.json  ...
  S2-<story_id>/
  ...
  pooled-metrics.json
  pre-registration.md
```

## 8. Ngoài phạm vi (không làm trong EVAL-02)

Giữ nguyên danh sách "Not justified" của EVAL-01:

- Không đổi embedding model, version hay dimension.
- Không tinh chỉnh lại trọng số hybrid-v1, kể cả trên corpus mới, trừ khi có một ADR riêng sau EVAL-02.
- Không thêm ANN/HNSW/IVFFlat hay vector DB chuyên dụng.
- Không nới temporal cutoff.
- Không đụng P8-05 (vẫn `BLOCKED_PENDING_STABILITY`).

## 9. Rủi ro

| Rủi ro | Giảm thiểu |
|---|---|
| Truyện tổng hợp quá "sạch", dễ hơn truyện thật | Có S5 public domain; story bible cố ý cài mâu thuẫn, lời khai sai, tên gần giống nhau |
| Thiên lệch do cùng một họ model viết truyện và trả lời | Dùng model khác để viết truyện; reviewer độc lập |
| Gold sinh từ bible bị sai | Người kiểm tra 20% theo mẫu ngẫu nhiên phân tầng theo archetype; sai > 5% thì kiểm toàn bộ truyện đó |
| Contamination ở S5 | Đổi tên thực thể; không dùng S5 cho leakage traps |
| Rò rỉ holdout (vô tình xem gold S4) | Gold S4 chỉ nằm ở `.eval-private/`; commit SHA trước khi chạy; người dựng S4 không tham gia chỉnh policy |
| Tiếng Việt: tách từ, xưng hô làm entity overlap kém | Báo cáo riêng S2 và nhóm cross-lingual; không gộp che mất lỗi |
| Quota / chi phí provider | Retrieval và packing gần như không tốn lời gọi sinh văn bản; generation tổng khoảng 240 lời gọi, chạy qua `budget_gateway` / key pool hiện có |

## 10. Quyết định còn mở

1. ~~Tỷ lệ truyện tổng hợp / public domain~~ → **ĐÃ CHỐT (2026-12-01): 4 tổng hợp (S1–S4) + 1 public domain (S5).** S5 = một tiểu thuyết Hồ Biểu Chánh (đã chốt); tên tác phẩm cụ thể còn mở, chọn theo tiêu chí ở mục 3.2.
2. ~~Model dùng để viết truyện tổng hợp~~ → **ĐÃ CHỐT (2026-12-01): GPT Sol** (khác họ với `gemini-3.5-flash-lite` đang được đánh giá). Lượt chạy dự kiến sau khi quota reset khoảng 19:00 ngày 2026-12-01. Ghi vào `story_manifest.json` của mỗi truyện: `generator_model` (tên/phiên bản chính xác như giao diện hiển thị), ngày sinh, các tham số (nếu có), và prompt/story bible đã dùng.
3. Ai chấm blind review: Astra, người, hay LLM-judge được hiệu chỉnh bằng người trên 20% số case.
4. Ngôn ngữ của S4 holdout.
5. Chốt các ngưỡng ở mục 5 vào `pre-registration.md`.

## 11. Handoff (cập nhật 2026-12-01)

Dành cho người hoặc máy tiếp tục công việc mà không có lịch sử hội thoại.

### Đã chốt
- Tỷ lệ nguồn: **4 truyện tổng hợp (S1–S4) + 1 truyện public domain (S5)**.
- S5: **một tiểu thuyết của Hồ Biểu Chánh**. Tên tác phẩm chưa chọn; chọn theo tiêu chí ở mục 3.2.
- Model viết truyện tổng hợp: **GPT Sol**. Chạy sau khi quota reset khoảng 19:00 ngày 2026-12-01. Người dùng tự chạy trên giao diện GPT; agent không gọi trực tiếp được.

### Đã làm thêm (2026-12-01, tối)
- Story bible + prompt GPT Sol cho S1–S3: `.data/Frozen_v2/<story_id>/story_bible.json` và `gpt_sol_prompt.md` (prompt không chứa query seed/gold).
- `scripts/eval02_bible.py`: kiểm tra bible (cutoff/grade, số seed theo mục 4.1, supersession) và sinh lại prompt. Chạy: `python scripts/eval02_bible.py .data/Frozen_v2/<story_id>/story_bible.json`.

### Chưa làm
- Chưa có story bible cho S4 (chờ chốt ngôn ngữ; bible để trong `.eval-private/`, chỉ commit SHA256). Chưa sinh truyện S1–S3.
- Chưa xác minh giấy phép hay nguồn văn bản cho S5.
- Chưa có `pre-registration.md`, các ngưỡng ở mục 5 vẫn chỉ là đề xuất.
- Chưa có script hay dữ liệu nào của EVAL-02.

### Còn mở (mục 10)
3. Ai chấm blind review.
4. Ngôn ngữ của S4 holdout.
5. Chốt ngưỡng vào `pre-registration.md`.

### Bước tiếp theo đề xuất
1. Trước 19:00: soạn story bible cho S1–S4 theo mục 3 và 4.1. Mỗi sự thật cài vào truyện ghi rõ: `fact_id`, chương xuất hiện, chương bị thay thế/bác bỏ, nhân vật, archetype dự kiến. Soạn kèm prompt để dán vào GPT Sol.
   - **Không** đưa story bible của S4 vào repo công khai; để trong `.eval-private/` (đã gitignore) và chỉ commit SHA256.
2. Sau 19:00: sinh truyện S1–S3 bằng GPT Sol, ghi metadata vào `story_manifest.json`. S4 sinh riêng, giữ kín.
3. Chọn tác phẩm Hồ Biểu Chánh cho S5, chạy kiểm tra contamination 5 câu.

### Tham chiếu
- Baseline và schema dữ liệu: `.data/Frozen_v1/` (đặc biệt `core_gold_queries.json`, `story_manifest.json`, `dataset_report.md`).
- Kết quả và giới hạn của EVAL-01: `docs/development/EVAL-01-FINAL-CLOSURE.md`.
- Quy trình sealed/blind: `docs/development/EVAL-01O-SEALED-LIVE-RELEVANCE-DENSITY-runbook.md`.
- Quy tắc phase: `docs/development/EVALUATION-PILOT-RUNBOOK.md`.
- Lưu ý: `.eval-private/` bị gitignore nên **không** đi theo git. File private của EVAL-01 vẫn chỉ nằm trên máy cũ.
