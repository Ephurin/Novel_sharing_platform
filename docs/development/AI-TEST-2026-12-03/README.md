# Kiểm thử lặp lại các tính năng AI (2026-12-03)

- Mã nguồn được kiểm: `b460c2aae926aa6a7e3b8d1c7b6efde2c14b4269` (git worktree tách rời tại origin/main, ngoài checkout dùng chung)
- Mọi lần chạy có ghi dữ liệu dùng DB tạm `ephurin_test_*`, xoá khi xong; wrapper dừng nếu bất kỳ biến DB nào trỏ ra ngoài tiền tố này.
- Fingerprint DB dùng chung `ephurin`: mọi schema (public, narrative) và MongoDB, đo trước và sau từng đợt.

## Trạng thái các đợt

Cột "Bộ đạt" tính theo cả bộ (một bộ có một ca lỗi là FAIL); cột "Ca đạt" tính theo từng ca/test (lớp A: số test pytest/node).

| Đợt | Số lần chạy bộ | Bộ đạt | Ca đạt | Fingerprint trước → sau | Thay đổi | DB tạm còn sót |
|---|---|---|---|---|---|---|
| dot1-lop-A | 9 | 6/9 | 3678/3699 (99.4%) | `755f24309ea66a76` → `755f24309ea66a76` | không | không |
| dot2-lop-B | 24 | 15/24 | 48/57 (84.2%) | `755f24309ea66a76` → `755f24309ea66a76` | không | không |
| dot3-lop-C | 4 | 0/4 | 28/32 (87.5%) | `755f24309ea66a76` → `755f24309ea66a76` | không | không |
| dot4-p1-final | 2 | 0/2 | 28/34 (82.4%) | `755f24309ea66a76` → `755f24309ea66a76` | không | không |
| Lớp D (Gemini thật) | chưa chạy | | | | | |

Lớp D chưa chạy: chưa có tệp `.env.demo` chứa khoá Gemini (điều kiện của yêu cầu).

## Ma trận tính năng × lớp kiểm thử

| Tính năng | Lớp | Bộ kiểm thử | Số lần chạy | Số lần đạt | Tỉ lệ đạt |
|---|---|---|---|---|---|
| 1. Writing Copilot gợi ý, dự phòng, timeout (TC-AI-04, TC-AI-06) | A | backend (A3, cả bộ AI) | 3 | 3 | 100% |
| 1. Writing Copilot gợi ý, dự phòng, timeout (TC-AI-04, TC-AI-06) | B (độ bền) | R06 Phân quyền: độc giả và tác giả không sở hữu truyện bị 403 | 3 | 3 | 100% |
| 1. Writing Copilot gợi ý, dự phòng, timeout (TC-AI-04, TC-AI-06) | B (độ bền) | R10 TC-AI-04/06 Copilot: gợi ý được; 503, treo, tắt đều trả AI_001 trong 5 giây | 3 | 3 | 100% |
| 2. Trợ lý sáng tác: bản nháp tạo/chấp nhận/từ chối/bỏ qua | A | ai-service pytest (A1+A2) | 3 | 3 | 100% |
| 2. Trợ lý sáng tác: bản nháp tạo/chấp nhận/từ chối/bỏ qua | A | backend (A3, cả bộ AI) | 3 | 3 | 100% |
| 2. Trợ lý sáng tác: bản nháp tạo/chấp nhận/từ chối/bỏ qua | B | B01 run_ai_pipe_01 (closed loop, trong bộ nhớ) | 3 | 3 | 100% |
| 2. Trợ lý sáng tác: bản nháp tạo/chấp nhận/từ chối/bỏ qua | B | B02 run_ai_pipe_01a + verify_01 (persistence) | 3 | 3 | 100% |
| 2. Trợ lý sáng tác: bản nháp tạo/chấp nhận/từ chối/bỏ qua | B | B03 run_ai_pipe_01b (main E2E) | 3 | 0 | 0% |
| 2. Trợ lý sáng tác: bản nháp tạo/chấp nhận/từ chối/bỏ qua | B (độ bền) | R02 Tác giả quyết định: bản nháp AI chưa chấp nhận không đổi chương và bộ nhớ | 3 | 3 | 100% |
| 2. Trợ lý sáng tác: bản nháp tạo/chấp nhận/từ chối/bỏ qua | B (độ bền) | R03 Gửi lại cùng yêu cầu viết (idempotent) trả cùng job | 3 | 3 | 100% |
| 2. Trợ lý sáng tác: bản nháp tạo/chấp nhận/từ chối/bỏ qua | B (độ bền) | R05 Hai yêu cầu viết đồng thời trên cùng truyện | 3 | 3 | 100% |
| 2. Trợ lý sáng tác: bản nháp tạo/chấp nhận/từ chối/bỏ qua | B (độ bền) | R06 Phân quyền: độc giả và tác giả không sở hữu truyện bị 403 | 3 | 3 | 100% |
| 2. Trợ lý sáng tác: bản nháp tạo/chấp nhận/từ chối/bỏ qua | B (độ bền) | R09 AI service tắt rồi khởi động lại: lỗi nhanh khi tắt, chạy lại được sau đó | 3 | 3 | 100% |
| 2. Trợ lý sáng tác: bản nháp tạo/chấp nhận/từ chối/bỏ qua | B (độ bền) | R11a LLM của ai-service lỗi, cấu hình mặc định: không đưa văn bản giữ chỗ ra như bản nháp AI | 3 | 0 | 0% |
| 2. Trợ lý sáng tác: bản nháp tạo/chấp nhận/từ chối/bỏ qua | B (độ bền) | R11b LLM của ai-service lỗi, tắt dự phòng cục bộ: job thất bại có mã lỗi, chương không đổi | 3 | 3 | 100% |
| 2. Trợ lý sáng tác: bản nháp tạo/chấp nhận/từ chối/bỏ qua | C | UI-AI-01 Tạo bản nháp AI rồi chấp nhận (chrome) | 2 | 2 | 100% |
| 2. Trợ lý sáng tác: bản nháp tạo/chấp nhận/từ chối/bỏ qua | C | UI-AI-01 Tạo bản nháp AI rồi chấp nhận (edge) | 2 | 2 | 100% |
| 2. Trợ lý sáng tác: bản nháp tạo/chấp nhận/từ chối/bỏ qua | C | UI-AI-02 Tạo bản nháp AI rồi từ chối (chrome) | 2 | 2 | 100% |
| 2. Trợ lý sáng tác: bản nháp tạo/chấp nhận/từ chối/bỏ qua | C | UI-AI-02 Tạo bản nháp AI rồi từ chối (edge) | 2 | 2 | 100% |
| 3. Story Brain: phân tích, đề xuất, hồ sơ, gộp/loại, sửa, khoá quan hệ, bộ nhớ | A | ai-service pytest (A1+A2) | 3 | 0 | 0% |
| 3. Story Brain: phân tích, đề xuất, hồ sơ, gộp/loại, sửa, khoá quan hệ, bộ nhớ | A | backend (A3, cả bộ AI) | 3 | 3 | 100% |
| 3. Story Brain: phân tích, đề xuất, hồ sơ, gộp/loại, sửa, khoá quan hệ, bộ nhớ | B | B01 run_ai_pipe_01 (closed loop, trong bộ nhớ) | 3 | 3 | 100% |
| 3. Story Brain: phân tích, đề xuất, hồ sơ, gộp/loại, sửa, khoá quan hệ, bộ nhớ | B | B02 run_ai_pipe_01a + verify_01 (persistence) | 3 | 3 | 100% |
| 3. Story Brain: phân tích, đề xuất, hồ sơ, gộp/loại, sửa, khoá quan hệ, bộ nhớ | B | B03 run_ai_pipe_01b (main E2E) | 3 | 0 | 0% |
| 3. Story Brain: phân tích, đề xuất, hồ sơ, gộp/loại, sửa, khoá quan hệ, bộ nhớ | B (độ bền) | R06 Phân quyền: độc giả và tác giả không sở hữu truyện bị 403 | 3 | 3 | 100% |
| 3. Story Brain: phân tích, đề xuất, hồ sơ, gộp/loại, sửa, khoá quan hệ, bộ nhớ | B (độ bền) | R08 Chương tiếng Việt có dấu, dài ~30.000 ký tự: phân tích lại hoàn tất | 3 | 3 | 100% |
| 3. Story Brain: phân tích, đề xuất, hồ sơ, gộp/loại, sửa, khoá quan hệ, bộ nhớ | C | UI-AI-03 Phân tích lại chương: đề xuất chờ duyệt, bộ nhớ chưa đổi (chrome) | 2 | 2 | 100% |
| 3. Story Brain: phân tích, đề xuất, hồ sơ, gộp/loại, sửa, khoá quan hệ, bộ nhớ | C | UI-AI-03 Phân tích lại chương: đề xuất chờ duyệt, bộ nhớ chưa đổi (edge) | 2 | 2 | 100% |
| 3. Story Brain: phân tích, đề xuất, hồ sơ, gộp/loại, sửa, khoá quan hệ, bộ nhớ | C | UI-AI-04 Duyệt nhóm đề xuất thì bộ nhớ được cập nhật (chrome) | 2 | 2 | 100% |
| 3. Story Brain: phân tích, đề xuất, hồ sơ, gộp/loại, sửa, khoá quan hệ, bộ nhớ | C | UI-AI-04 Duyệt nhóm đề xuất thì bộ nhớ được cập nhật (edge) | 2 | 2 | 100% |
| 3. Story Brain: phân tích, đề xuất, hồ sơ, gộp/loại, sửa, khoá quan hệ, bộ nhớ | C | UI-AI-05 Loại đề xuất thì bộ nhớ giữ nguyên (chrome) | 2 | 2 | 100% |
| 3. Story Brain: phân tích, đề xuất, hồ sơ, gộp/loại, sửa, khoá quan hệ, bộ nhớ | C | UI-AI-05 Loại đề xuất thì bộ nhớ giữ nguyên (edge) | 2 | 2 | 100% |
| 3. Story Brain: phân tích, đề xuất, hồ sơ, gộp/loại, sửa, khoá quan hệ, bộ nhớ | C | UI-AI-06 Cẩm nang thế giới hiện dữ liệu đã duyệt (chrome) | 2 | 2 | 100% |
| 3. Story Brain: phân tích, đề xuất, hồ sơ, gộp/loại, sửa, khoá quan hệ, bộ nhớ | C | UI-AI-06 Cẩm nang thế giới hiện dữ liệu đã duyệt (edge) | 2 | 2 | 100% |
| 4. Thiết lập ban đầu, kích hoạt, sửa luật thế giới | A | ai-service pytest (A1+A2) | 3 | 3 | 100% |
| 4. Thiết lập ban đầu, kích hoạt, sửa luật thế giới | B | B04 run_ai_pipe_02a + verify (idea bootstrap) | 3 | 3 | 100% |
| 5. Khởi tạo từ ý tưởng/dàn ý, story plans | A | ai-service pytest (A1+A2) | 3 | 3 | 100% |
| 5. Khởi tạo từ ý tưởng/dàn ý, story plans | B | B04 run_ai_pipe_02a + verify (idea bootstrap) | 3 | 3 | 100% |
| 5. Khởi tạo từ ý tưởng/dàn ý, story plans | B | B05 run_ai_pipe_02b + verify (outline planning) | 3 | 3 | 100% |
| 6. Brainstorm | A | ai-service pytest (A1+A2) | 3 | 3 | 100% |
| 6. Brainstorm | B (độ bền) | R06 Phân quyền: độc giả và tác giả không sở hữu truyện bị 403 | 3 | 3 | 100% |
| 6. Brainstorm | P | p1_final_acceptance --builtin-fake (mỗi lần 14/17 bước) | 2 | 0 | 0% |
| 7. Nhập bản thảo và trích xuất | A | ai-service pytest (A1+A2) | 3 | 3 | 100% |
| 7. Nhập bản thảo và trích xuất | A | backend (A3, cả bộ AI) | 3 | 3 | 100% |
| 7. Nhập bản thảo và trích xuất | B | B01 run_ai_pipe_01 (closed loop, trong bộ nhớ) | 3 | 3 | 100% |
| 7. Nhập bản thảo và trích xuất | B | B02 run_ai_pipe_01a + verify_01 (persistence) | 3 | 3 | 100% |
| 7. Nhập bản thảo và trích xuất | B (độ bền) | R01 Tác giả quyết định: đề xuất chưa duyệt không vào bộ nhớ chính thức | 3 | 3 | 100% |
| 7. Nhập bản thảo và trích xuất | B (độ bền) | R04 Gửi lại bootstrap cùng khoá: không tạo job mới | 3 | 3 | 100% |
| 7. Nhập bản thảo và trích xuất | B (độ bền) | R09 AI service tắt rồi khởi động lại: lỗi nhanh khi tắt, chạy lại được sau đó | 3 | 3 | 100% |
| 7. Nhập bản thảo và trích xuất | C | UI-AI-07 Nhập bản thảo vào truyện mới rồi kích hoạt Story Brain (chrome) | 2 | 2 | 100% |
| 7. Nhập bản thảo và trích xuất | C | UI-AI-07 Nhập bản thảo vào truyện mới rồi kích hoạt Story Brain (edge) | 2 | 2 | 100% |
| 7. Nhập bản thảo và trích xuất | C | UI-AI-08 Nhập bản thảo nối tiếp vào truyện đã có Story Brain (chrome) | 2 | 0 | 0% |
| 7. Nhập bản thảo và trích xuất | C | UI-AI-08 Nhập bản thảo nối tiếp vào truyện đã có Story Brain (edge) | 2 | 0 | 0% |
| 8. Kiểm tra nhất quán (TC-AI-05) | A | ai-service pytest (A1+A2) | 3 | 3 | 100% |
| 8. Kiểm tra nhất quán (TC-AI-05) | B (độ bền) | R07 TC-AI-05 kiểm tra nhất quán: có cảnh báo, không tự sửa | 3 | 3 | 100% |
| 8. Kiểm tra nhất quán (TC-AI-05) | P | p1_final_acceptance --builtin-fake (mỗi lần 14/17 bước) | 2 | 0 | 0% |
| 9. Bộ điều khiển tự động | A | ai-service pytest (A1+A2) | 3 | 3 | 100% |
| 9. Bộ điều khiển tự động | A | backend (A3, cả bộ AI) | 3 | 3 | 100% |
| 9. Bộ điều khiển tự động | B | B06 run_ai_pipe_03a + verify (autonomous) | 3 | 3 | 100% |
| 10. Lấy ngữ cảnh (CTX-RD-01, semantic retrieval) | A | ai-service pytest (A1+A2) | 3 | 3 | 100% |
| 10. Lấy ngữ cảnh (CTX-RD-01, semantic retrieval) | B | B07 verify_ctx_rd_01_live_acceptance (qua wrapper) | 3 | 0 | 0% |
| ★. Tác giả quyết định (AI không ghi bộ nhớ khi chưa duyệt) | A | ai-service pytest (A1+A2) | 3 | 3 | 100% |
| ★. Tác giả quyết định (AI không ghi bộ nhớ khi chưa duyệt) | A | backend (A3, cả bộ AI) | 3 | 3 | 100% |
| ★. Tác giả quyết định (AI không ghi bộ nhớ khi chưa duyệt) | B | B02 run_ai_pipe_01a + verify_01 (persistence) | 3 | 3 | 100% |
| ★. Tác giả quyết định (AI không ghi bộ nhớ khi chưa duyệt) | B | B05 run_ai_pipe_02b + verify (outline planning) | 3 | 3 | 100% |
| ★. Tác giả quyết định (AI không ghi bộ nhớ khi chưa duyệt) | B | B06 run_ai_pipe_03a + verify (autonomous) | 3 | 3 | 100% |
| ★. Tác giả quyết định (AI không ghi bộ nhớ khi chưa duyệt) | B (độ bền) | R01 Tác giả quyết định: đề xuất chưa duyệt không vào bộ nhớ chính thức | 3 | 3 | 100% |
| ★. Tác giả quyết định (AI không ghi bộ nhớ khi chưa duyệt) | B (độ bền) | R02 Tác giả quyết định: bản nháp AI chưa chấp nhận không đổi chương và bộ nhớ | 3 | 3 | 100% |
| ★. Tác giả quyết định (AI không ghi bộ nhớ khi chưa duyệt) | C | UI-AI-01 Tạo bản nháp AI rồi chấp nhận (chrome) | 2 | 2 | 100% |
| ★. Tác giả quyết định (AI không ghi bộ nhớ khi chưa duyệt) | C | UI-AI-01 Tạo bản nháp AI rồi chấp nhận (edge) | 2 | 2 | 100% |
| ★. Tác giả quyết định (AI không ghi bộ nhớ khi chưa duyệt) | C | UI-AI-02 Tạo bản nháp AI rồi từ chối (chrome) | 2 | 2 | 100% |
| ★. Tác giả quyết định (AI không ghi bộ nhớ khi chưa duyệt) | C | UI-AI-02 Tạo bản nháp AI rồi từ chối (edge) | 2 | 2 | 100% |
| ★. Tác giả quyết định (AI không ghi bộ nhớ khi chưa duyệt) | C | UI-AI-03 Phân tích lại chương: đề xuất chờ duyệt, bộ nhớ chưa đổi (chrome) | 2 | 2 | 100% |
| ★. Tác giả quyết định (AI không ghi bộ nhớ khi chưa duyệt) | C | UI-AI-03 Phân tích lại chương: đề xuất chờ duyệt, bộ nhớ chưa đổi (edge) | 2 | 2 | 100% |
| ★. Tác giả quyết định (AI không ghi bộ nhớ khi chưa duyệt) | C | UI-AI-05 Loại đề xuất thì bộ nhớ giữ nguyên (chrome) | 2 | 2 | 100% |
| ★. Tác giả quyết định (AI không ghi bộ nhớ khi chưa duyệt) | C | UI-AI-05 Loại đề xuất thì bộ nhớ giữ nguyên (edge) | 2 | 2 | 100% |
| ★. Tác giả quyết định (AI không ghi bộ nhớ khi chưa duyệt) | C | UI-AI-07 Nhập bản thảo vào truyện mới rồi kích hoạt Story Brain (chrome) | 2 | 2 | 100% |
| ★. Tác giả quyết định (AI không ghi bộ nhớ khi chưa duyệt) | C | UI-AI-07 Nhập bản thảo vào truyện mới rồi kích hoạt Story Brain (edge) | 2 | 2 | 100% |
| —. Hạ tầng và hồi quy khác (settings, migrations, live_retest*_fixes...) | A | ai-service pytest (A1+A2) | 3 | 3 | 100% |
| TC-AI-01, TC-AI-02, TC-AI-03 | — | — | 0 | 0 |  |

## Ca không ổn định (flaky)

Không có ca nào lúc đạt lúc lỗi qua các lần chạy chính thức (mọi lỗi đều lặp lại ở mọi lần chạy, xem mục Lỗi).

## Từng lần chạy

| Đợt | Bộ kiểm thử | Lần | Đạt/Tổng | Lỗi | Bỏ qua | Kết quả | Thời gian |
|---|---|---|---|---|---|---|---|
| dot1-lop-A | A1 ai-service pytest (không postgres) | 1 | 664/706 | 0 | 42 | PASS | 25s |
| dot1-lop-A | A2 ai-service pytest postgres_integration | 1 | 445/462 | 7 | 10 | FAIL | 135s |
| dot1-lop-A | A3 backend AI tests (run-isolated-tests) | 1 | 117/117 | 0 | 0 | PASS | 14s |
| dot1-lop-A | A1 ai-service pytest (không postgres) | 2 | 664/706 | 0 | 42 | PASS | 24s |
| dot1-lop-A | A2 ai-service pytest postgres_integration | 2 | 445/462 | 7 | 10 | FAIL | 139s |
| dot1-lop-A | A3 backend AI tests (run-isolated-tests) | 2 | 117/117 | 0 | 0 | PASS | 14s |
| dot1-lop-A | A1 ai-service pytest (không postgres) | 3 | 664/706 | 0 | 42 | PASS | 24s |
| dot1-lop-A | A2 ai-service pytest postgres_integration | 3 | 445/462 | 7 | 10 | FAIL | 137s |
| dot1-lop-A | A3 backend AI tests (run-isolated-tests) | 3 | 117/117 | 0 | 0 | PASS | 14s |
| dot2-lop-B | B01 run_ai_pipe_01 (closed loop, trong bộ nhớ) | 1 | 15/15 | 0 | 0 | PASS | 1s |
| dot2-lop-B | B02 run_ai_pipe_01a + verify_01 (persistence) | 1 | 15/15 | 0 | 0 | PASS | 45s |
| dot2-lop-B | B03 run_ai_pipe_01b (main E2E) | 1 | 1 bước đạt rồi dừng (exit 1) | 0 | 0 | FAIL | 38s |
| dot2-lop-B | B04 run_ai_pipe_02a + verify (idea bootstrap) | 1 | 13/13 | 0 | 0 | PASS | 43s |
| dot2-lop-B | B05 run_ai_pipe_02b + verify (outline planning) | 1 | 16/16 | 0 | 0 | PASS | 44s |
| dot2-lop-B | B06 run_ai_pipe_03a + verify (autonomous) | 1 | 18/18 | 0 | 0 | PASS | 58s |
| dot2-lop-B | B07 verify_ctx_rd_01_live_acceptance (qua wrapper) | 1 | 5/8 | 3 | 0 | FAIL | 7s |
| dot2-lop-B | R  ca độ bền (R01–R11) | 1 | 11/12 | 1 | 0 | FAIL | 103s |
| dot2-lop-B | R01 Tác giả quyết định: đề xuất chưa duyệt không vào bộ nhớ chính thức | 1 | 1/1 | 0 | 0 | PASS | 1.4s |
| dot2-lop-B | R02 Tác giả quyết định: bản nháp AI chưa chấp nhận không đổi chương và bộ nhớ | 1 | 1/1 | 0 | 0 | PASS | 1.2s |
| dot2-lop-B | R03 Gửi lại cùng yêu cầu viết (idempotent) trả cùng job | 1 | 1/1 | 0 | 0 | PASS | 0.1s |
| dot2-lop-B | R04 Gửi lại bootstrap cùng khoá: không tạo job mới | 1 | 1/1 | 0 | 0 | PASS | 0.0s |
| dot2-lop-B | R05 Hai yêu cầu viết đồng thời trên cùng truyện | 1 | 1/1 | 0 | 0 | PASS | 1.2s |
| dot2-lop-B | R06 Phân quyền: độc giả và tác giả không sở hữu truyện bị 403 | 1 | 1/1 | 0 | 0 | PASS | 0.6s |
| dot2-lop-B | R07 TC-AI-05 kiểm tra nhất quán: có cảnh báo, không tự sửa | 1 | 1/1 | 0 | 0 | PASS | 0.3s |
| dot2-lop-B | R08 Chương tiếng Việt có dấu, dài ~30.000 ký tự: phân tích lại hoàn tất | 1 | 1/1 | 0 | 0 | PASS | 0.2s |
| dot2-lop-B | R09 AI service tắt rồi khởi động lại: lỗi nhanh khi tắt, chạy lại được sau đó | 1 | 1/1 | 0 | 0 | PASS | 2.9s |
| dot2-lop-B | R10 TC-AI-04/06 Copilot: gợi ý được; 503, treo, tắt đều trả AI_001 trong 5 giây | 1 | 1/1 | 0 | 0 | PASS | 3.1s |
| dot2-lop-B | R11a LLM của ai-service lỗi, cấu hình mặc định: không đưa văn bản giữ chỗ ra như bản nháp AI | 1 | 0/1 | 1 | 0 | FAIL | 26.4s |
| dot2-lop-B | R11b LLM của ai-service lỗi, tắt dự phòng cục bộ: job thất bại có mã lỗi, chương không đổi | 1 | 1/1 | 0 | 0 | PASS | 26.4s |
| dot2-lop-B | B01 run_ai_pipe_01 (closed loop, trong bộ nhớ) | 2 | 15/15 | 0 | 0 | PASS | 1s |
| dot2-lop-B | B02 run_ai_pipe_01a + verify_01 (persistence) | 2 | 15/15 | 0 | 0 | PASS | 45s |
| dot2-lop-B | B03 run_ai_pipe_01b (main E2E) | 2 | 1 bước đạt rồi dừng (exit 1) | 0 | 0 | FAIL | 39s |
| dot2-lop-B | B04 run_ai_pipe_02a + verify (idea bootstrap) | 2 | 13/13 | 0 | 0 | PASS | 44s |
| dot2-lop-B | B05 run_ai_pipe_02b + verify (outline planning) | 2 | 16/16 | 0 | 0 | PASS | 43s |
| dot2-lop-B | B06 run_ai_pipe_03a + verify (autonomous) | 2 | 18/18 | 0 | 0 | PASS | 58s |
| dot2-lop-B | B07 verify_ctx_rd_01_live_acceptance (qua wrapper) | 2 | 5/8 | 3 | 0 | FAIL | 7s |
| dot2-lop-B | R  ca độ bền (R01–R11) | 2 | 11/12 | 1 | 0 | FAIL | 101s |
| dot2-lop-B | R01 Tác giả quyết định: đề xuất chưa duyệt không vào bộ nhớ chính thức | 2 | 1/1 | 0 | 0 | PASS | 1.5s |
| dot2-lop-B | R02 Tác giả quyết định: bản nháp AI chưa chấp nhận không đổi chương và bộ nhớ | 2 | 1/1 | 0 | 0 | PASS | 1.2s |
| dot2-lop-B | R03 Gửi lại cùng yêu cầu viết (idempotent) trả cùng job | 2 | 1/1 | 0 | 0 | PASS | 0.1s |
| dot2-lop-B | R04 Gửi lại bootstrap cùng khoá: không tạo job mới | 2 | 1/1 | 0 | 0 | PASS | 0.0s |
| dot2-lop-B | R05 Hai yêu cầu viết đồng thời trên cùng truyện | 2 | 1/1 | 0 | 0 | PASS | 1.2s |
| dot2-lop-B | R06 Phân quyền: độc giả và tác giả không sở hữu truyện bị 403 | 2 | 1/1 | 0 | 0 | PASS | 0.6s |
| dot2-lop-B | R07 TC-AI-05 kiểm tra nhất quán: có cảnh báo, không tự sửa | 2 | 1/1 | 0 | 0 | PASS | 0.3s |
| dot2-lop-B | R08 Chương tiếng Việt có dấu, dài ~30.000 ký tự: phân tích lại hoàn tất | 2 | 1/1 | 0 | 0 | PASS | 0.2s |
| dot2-lop-B | R09 AI service tắt rồi khởi động lại: lỗi nhanh khi tắt, chạy lại được sau đó | 2 | 1/1 | 0 | 0 | PASS | 2.9s |
| dot2-lop-B | R10 TC-AI-04/06 Copilot: gợi ý được; 503, treo, tắt đều trả AI_001 trong 5 giây | 2 | 1/1 | 0 | 0 | PASS | 3.1s |
| dot2-lop-B | R11a LLM của ai-service lỗi, cấu hình mặc định: không đưa văn bản giữ chỗ ra như bản nháp AI | 2 | 0/1 | 1 | 0 | FAIL | 26.4s |
| dot2-lop-B | R11b LLM của ai-service lỗi, tắt dự phòng cục bộ: job thất bại có mã lỗi, chương không đổi | 2 | 1/1 | 0 | 0 | PASS | 26.4s |
| dot2-lop-B | B01 run_ai_pipe_01 (closed loop, trong bộ nhớ) | 3 | 15/15 | 0 | 0 | PASS | 1s |
| dot2-lop-B | B02 run_ai_pipe_01a + verify_01 (persistence) | 3 | 15/15 | 0 | 0 | PASS | 45s |
| dot2-lop-B | B03 run_ai_pipe_01b (main E2E) | 3 | 1 bước đạt rồi dừng (exit 1) | 0 | 0 | FAIL | 36s |
| dot2-lop-B | B04 run_ai_pipe_02a + verify (idea bootstrap) | 3 | 13/13 | 0 | 0 | PASS | 42s |
| dot2-lop-B | B05 run_ai_pipe_02b + verify (outline planning) | 3 | 16/16 | 0 | 0 | PASS | 43s |
| dot2-lop-B | B06 run_ai_pipe_03a + verify (autonomous) | 3 | 18/18 | 0 | 0 | PASS | 58s |
| dot2-lop-B | B07 verify_ctx_rd_01_live_acceptance (qua wrapper) | 3 | 5/8 | 3 | 0 | FAIL | 7s |
| dot2-lop-B | R  ca độ bền (R01–R11) | 3 | 11/12 | 1 | 0 | FAIL | 103s |
| dot2-lop-B | R01 Tác giả quyết định: đề xuất chưa duyệt không vào bộ nhớ chính thức | 3 | 1/1 | 0 | 0 | PASS | 1.5s |
| dot2-lop-B | R02 Tác giả quyết định: bản nháp AI chưa chấp nhận không đổi chương và bộ nhớ | 3 | 1/1 | 0 | 0 | PASS | 1.2s |
| dot2-lop-B | R03 Gửi lại cùng yêu cầu viết (idempotent) trả cùng job | 3 | 1/1 | 0 | 0 | PASS | 0.1s |
| dot2-lop-B | R04 Gửi lại bootstrap cùng khoá: không tạo job mới | 3 | 1/1 | 0 | 0 | PASS | 0.0s |
| dot2-lop-B | R05 Hai yêu cầu viết đồng thời trên cùng truyện | 3 | 1/1 | 0 | 0 | PASS | 1.2s |
| dot2-lop-B | R06 Phân quyền: độc giả và tác giả không sở hữu truyện bị 403 | 3 | 1/1 | 0 | 0 | PASS | 0.6s |
| dot2-lop-B | R07 TC-AI-05 kiểm tra nhất quán: có cảnh báo, không tự sửa | 3 | 1/1 | 0 | 0 | PASS | 0.3s |
| dot2-lop-B | R08 Chương tiếng Việt có dấu, dài ~30.000 ký tự: phân tích lại hoàn tất | 3 | 1/1 | 0 | 0 | PASS | 0.2s |
| dot2-lop-B | R09 AI service tắt rồi khởi động lại: lỗi nhanh khi tắt, chạy lại được sau đó | 3 | 1/1 | 0 | 0 | PASS | 2.9s |
| dot2-lop-B | R10 TC-AI-04/06 Copilot: gợi ý được; 503, treo, tắt đều trả AI_001 trong 5 giây | 3 | 1/1 | 0 | 0 | PASS | 3.1s |
| dot2-lop-B | R11a LLM của ai-service lỗi, cấu hình mặc định: không đưa văn bản giữ chỗ ra như bản nháp AI | 3 | 0/1 | 1 | 0 | FAIL | 26.1s |
| dot2-lop-B | R11b LLM của ai-service lỗi, tắt dự phòng cục bộ: job thất bại có mã lỗi, chương không đổi | 3 | 1/1 | 0 | 0 | PASS | 26.4s |
| dot3-lop-C | C Selenium AI (Chrome) | 1 | 7/8 | 1 | 0 | FAIL | 119s |
| dot3-lop-C | UI-AI-01 Tạo bản nháp AI rồi chấp nhận (chrome) | 1 | 1/1 | 0 | 0 | PASS | 4.4s |
| dot3-lop-C | UI-AI-02 Tạo bản nháp AI rồi từ chối (chrome) | 1 | 1/1 | 0 | 0 | PASS | 6.5s |
| dot3-lop-C | UI-AI-03 Phân tích lại chương: đề xuất chờ duyệt, bộ nhớ chưa đổi (chrome) | 1 | 1/1 | 0 | 0 | PASS | 3.5s |
| dot3-lop-C | UI-AI-04 Duyệt nhóm đề xuất thì bộ nhớ được cập nhật (chrome) | 1 | 1/1 | 0 | 0 | PASS | 4.1s |
| dot3-lop-C | UI-AI-05 Loại đề xuất thì bộ nhớ giữ nguyên (chrome) | 1 | 1/1 | 0 | 0 | PASS | 4.5s |
| dot3-lop-C | UI-AI-06 Cẩm nang thế giới hiện dữ liệu đã duyệt (chrome) | 1 | 1/1 | 0 | 0 | PASS | 3.1s |
| dot3-lop-C | UI-AI-07 Nhập bản thảo vào truyện mới rồi kích hoạt Story Brain (chrome) | 1 | 1/1 | 0 | 0 | PASS | 9.3s |
| dot3-lop-C | UI-AI-08 Nhập bản thảo nối tiếp vào truyện đã có Story Brain (chrome) | 1 | 0/1 | 1 | 0 | FAIL | 3.2s |
| dot3-lop-C | C Selenium AI (Edge) | 1 | 7/8 | 1 | 0 | FAIL | 119s |
| dot3-lop-C | UI-AI-01 Tạo bản nháp AI rồi chấp nhận (edge) | 1 | 1/1 | 0 | 0 | PASS | 4.2s |
| dot3-lop-C | UI-AI-02 Tạo bản nháp AI rồi từ chối (edge) | 1 | 1/1 | 0 | 0 | PASS | 5.2s |
| dot3-lop-C | UI-AI-03 Phân tích lại chương: đề xuất chờ duyệt, bộ nhớ chưa đổi (edge) | 1 | 1/1 | 0 | 0 | PASS | 3.4s |
| dot3-lop-C | UI-AI-04 Duyệt nhóm đề xuất thì bộ nhớ được cập nhật (edge) | 1 | 1/1 | 0 | 0 | PASS | 4.1s |
| dot3-lop-C | UI-AI-05 Loại đề xuất thì bộ nhớ giữ nguyên (edge) | 1 | 1/1 | 0 | 0 | PASS | 4.5s |
| dot3-lop-C | UI-AI-06 Cẩm nang thế giới hiện dữ liệu đã duyệt (edge) | 1 | 1/1 | 0 | 0 | PASS | 3.1s |
| dot3-lop-C | UI-AI-07 Nhập bản thảo vào truyện mới rồi kích hoạt Story Brain (edge) | 1 | 1/1 | 0 | 0 | PASS | 10.2s |
| dot3-lop-C | UI-AI-08 Nhập bản thảo nối tiếp vào truyện đã có Story Brain (edge) | 1 | 0/1 | 1 | 0 | FAIL | 3.2s |
| dot3-lop-C | C Selenium AI (Chrome) | 2 | 7/8 | 1 | 0 | FAIL | 119s |
| dot3-lop-C | UI-AI-01 Tạo bản nháp AI rồi chấp nhận (chrome) | 2 | 1/1 | 0 | 0 | PASS | 4.2s |
| dot3-lop-C | UI-AI-02 Tạo bản nháp AI rồi từ chối (chrome) | 2 | 1/1 | 0 | 0 | PASS | 5.4s |
| dot3-lop-C | UI-AI-03 Phân tích lại chương: đề xuất chờ duyệt, bộ nhớ chưa đổi (chrome) | 2 | 1/1 | 0 | 0 | PASS | 4.1s |
| dot3-lop-C | UI-AI-04 Duyệt nhóm đề xuất thì bộ nhớ được cập nhật (chrome) | 2 | 1/1 | 0 | 0 | PASS | 4.1s |
| dot3-lop-C | UI-AI-05 Loại đề xuất thì bộ nhớ giữ nguyên (chrome) | 2 | 1/1 | 0 | 0 | PASS | 4.5s |
| dot3-lop-C | UI-AI-06 Cẩm nang thế giới hiện dữ liệu đã duyệt (chrome) | 2 | 1/1 | 0 | 0 | PASS | 3.1s |
| dot3-lop-C | UI-AI-07 Nhập bản thảo vào truyện mới rồi kích hoạt Story Brain (chrome) | 2 | 1/1 | 0 | 0 | PASS | 10.4s |
| dot3-lop-C | UI-AI-08 Nhập bản thảo nối tiếp vào truyện đã có Story Brain (chrome) | 2 | 0/1 | 1 | 0 | FAIL | 3.2s |
| dot3-lop-C | C Selenium AI (Edge) | 2 | 7/8 | 1 | 0 | FAIL | 122s |
| dot3-lop-C | UI-AI-01 Tạo bản nháp AI rồi chấp nhận (edge) | 2 | 1/1 | 0 | 0 | PASS | 4.2s |
| dot3-lop-C | UI-AI-02 Tạo bản nháp AI rồi từ chối (edge) | 2 | 1/1 | 0 | 0 | PASS | 5.2s |
| dot3-lop-C | UI-AI-03 Phân tích lại chương: đề xuất chờ duyệt, bộ nhớ chưa đổi (edge) | 2 | 1/1 | 0 | 0 | PASS | 4.1s |
| dot3-lop-C | UI-AI-04 Duyệt nhóm đề xuất thì bộ nhớ được cập nhật (edge) | 2 | 1/1 | 0 | 0 | PASS | 4.1s |
| dot3-lop-C | UI-AI-05 Loại đề xuất thì bộ nhớ giữ nguyên (edge) | 2 | 1/1 | 0 | 0 | PASS | 5.9s |
| dot3-lop-C | UI-AI-06 Cẩm nang thế giới hiện dữ liệu đã duyệt (edge) | 2 | 1/1 | 0 | 0 | PASS | 3.1s |
| dot3-lop-C | UI-AI-07 Nhập bản thảo vào truyện mới rồi kích hoạt Story Brain (edge) | 2 | 1/1 | 0 | 0 | PASS | 11.3s |
| dot3-lop-C | UI-AI-08 Nhập bản thảo nối tiếp vào truyện đã có Story Brain (edge) | 2 | 0/1 | 1 | 0 | FAIL | 3.4s |
| dot4-p1-final | P p1_final_acceptance --builtin-fake | 1 | 14/17 | 3 | 0 | FAIL | 423s |
| dot4-p1-final | P-provision p1_final stage provision | 1 | 1/1 | 0 | 0 | PASS | 0.4s |
| dot4-p1-final | P-bridge-config p1_final stage bridge-config | 1 | 1/1 | 0 | 0 | PASS | 0.1s |
| dot4-p1-final | P-db-up p1_final stage db-up | 1 | 1/1 | 0 | 0 | PASS | 10.8s |
| dot4-p1-final | P-up p1_final stage up | 1 | 1/1 | 0 | 0 | PASS | 50.7s |
| dot4-p1-final | P-runtime-proof p1_final stage runtime-proof | 1 | 1/1 | 0 | 0 | PASS | 8.9s |
| dot4-p1-final | P-web-build p1_final stage web-build | 1 | 1/1 | 0 | 0 | PASS | 43.9s |
| dot4-p1-final | P-web-assets p1_final stage web-assets | 1 | 0/1 | 1 | 0 | FAIL | 5.1s |
| dot4-p1-final | P-web-units p1_final stage web-units | 1 | 1/1 | 0 | 0 | PASS | 3.1s |
| dot4-p1-final | P-web-mounted p1_final stage web-mounted | 1 | 1/1 | 0 | 0 | PASS | 69.6s |
| dot4-p1-final | P-ai-unit p1_final stage ai-unit | 1 | 1/1 | 0 | 0 | PASS | 25.0s |
| dot4-p1-final | P-ai-postgres p1_final stage ai-postgres | 1 | 0/1 | 1 | 0 | FAIL | 151.2s |
| dot4-p1-final | P-backend-regression p1_final stage backend-regression | 1 | 1/1 | 0 | 0 | PASS | 28.8s |
| dot4-p1-final | P-provider-before p1_final stage provider-before | 1 | 1/1 | 0 | 0 | PASS | 3.8s |
| dot4-p1-final | P-browser-review p1_final stage browser-review | 1 | 0/1 | 1 | 0 | FAIL | 4.8s |
| dot4-p1-final | P-provider-after p1_final stage provider-after | 1 | 1/1 | 0 | 0 | PASS | 3.8s |
| dot4-p1-final | P-cleanup-owned p1_final stage cleanup-owned | 1 | 1/1 | 0 | 0 | PASS | 0s |
| dot4-p1-final | P-down-volumes xoá container và volume (DB tạm) của project | 1 | 1/1 | 0 | 0 | PASS | 0s |
| dot4-p1-final | P p1_final_acceptance --builtin-fake | 2 | 14/17 | 3 | 0 | FAIL | 370s |
| dot4-p1-final | P-provision p1_final stage provision | 2 | 1/1 | 0 | 0 | PASS | 0.4s |
| dot4-p1-final | P-bridge-config p1_final stage bridge-config | 2 | 1/1 | 0 | 0 | PASS | 0.1s |
| dot4-p1-final | P-db-up p1_final stage db-up | 2 | 1/1 | 0 | 0 | PASS | 11.4s |
| dot4-p1-final | P-up p1_final stage up | 2 | 1/1 | 0 | 0 | PASS | 15.9s |
| dot4-p1-final | P-runtime-proof p1_final stage runtime-proof | 2 | 1/1 | 0 | 0 | PASS | 9.0s |
| dot4-p1-final | P-web-build p1_final stage web-build | 2 | 1/1 | 0 | 0 | PASS | 43.8s |
| dot4-p1-final | P-web-assets p1_final stage web-assets | 2 | 0/1 | 1 | 0 | FAIL | 5.1s |
| dot4-p1-final | P-web-units p1_final stage web-units | 2 | 1/1 | 0 | 0 | PASS | 2.8s |
| dot4-p1-final | P-web-mounted p1_final stage web-mounted | 2 | 1/1 | 0 | 0 | PASS | 59.4s |
| dot4-p1-final | P-ai-unit p1_final stage ai-unit | 2 | 1/1 | 0 | 0 | PASS | 25.9s |
| dot4-p1-final | P-ai-postgres p1_final stage ai-postgres | 2 | 0/1 | 1 | 0 | FAIL | 142.4s |
| dot4-p1-final | P-backend-regression p1_final stage backend-regression | 2 | 1/1 | 0 | 0 | PASS | 27.9s |
| dot4-p1-final | P-provider-before p1_final stage provider-before | 2 | 1/1 | 0 | 0 | PASS | 3.8s |
| dot4-p1-final | P-browser-review p1_final stage browser-review | 2 | 0/1 | 1 | 0 | FAIL | 4.9s |
| dot4-p1-final | P-provider-after p1_final stage provider-after | 2 | 1/1 | 0 | 0 | PASS | 3.7s |
| dot4-p1-final | P-cleanup-owned p1_final stage cleanup-owned | 2 | 1/1 | 0 | 0 | PASS | 0s |
| dot4-p1-final | P-down-volumes xoá container và volume (DB tạm) của project | 2 | 1/1 | 0 | 0 | PASS | 0s |

## Lỗi và ca không ổn định

Số mục theo nhóm: Lỗi sản phẩm 3, Script test cũ 4, Môi trường 1, Chưa triển khai 1.

| Mã | Nhóm | Ca | Flaky | Số lần lỗi | Mô tả |
|---|---|---|---|---|---|
| AI-T01 | Script test cũ | ai-service tests/test_entity_profile_remediation.py: 6 test h01/h02/h03 (WRITING_CONTEXT_AUTHORITY_DENIED) và h04 (IndexError do không có job hoàn tất) | không (lỗi ở mọi lượt) | mỗi lượt A2 đều 7 lỗi | Test sinh nội dung trên PostgreSQL nhưng không tạo bản ghi nền tảng (novels.author_id = ACTOR, chapters, chapter_revisions có content_hash khớp). Từ 2026-11-08 (000827dc, Ephurin) worker kiểm tra quyền qua writing_authority_snapshot và từ chối đúng thiết kế. Test sửa lần cuối 2026-10-27 (47b194bb, Ephurin). CI không đặt AX01_TEST_DATABASE_URL nên các test này luôn bị bỏ qua trên CI, lỗi không lộ ra. |
| AI-T02 | Script test cũ | scripts/run_ai_pipe_01b_main_e2e.py bước E2E-B1 (autosave) | không | mọi lượt | Script gửi PATCH /chapters/:id với content mà không có expectedVersion; từ 2026-10-21/23 (d8272a50 karasunosu, 8fd156f4 Ephurin) backend bắt buộc đọc phiên bản bản nháp trước khi lưu (428 DRAFT_VERSION_REQUIRED, quy tắc C04). Các bước sau (từ chối/chấp nhận bản nháp AI, Story Brain) không chạy tới. Script sửa lần cuối 2026-11-03 (9f4e22c3) nhưng chỉ về giới hạn xuất bản. |
| AI-T03 | Script test cũ | scripts/verify_ctx_rd_01_live_acceptance.py: Legacy smoke và Balanced-scope smoke (generation_status = failed) | không | mọi lượt (2 trên 8 kiểm tra; readiness, temporal safety, fallback/rollback đạt) | Harness sinh nội dung trực tiếp qua WritingService với repository PostgreSQL nhưng không tạo bản ghi nền tảng thuộc tác giả; từ 2026-11-08 lớp kiểm quyền writing_authority_snapshot từ chối. Script sửa lần cuối 2026-10-01 (4d073497, Ephurin). Phần lấy ngữ cảnh (preview, routing, budget, temporal) vẫn đạt. |
| AI-P01 | Lỗi sản phẩm | R11a: nhà cung cấp LLM của ai-service trả 503 / treo quá timeout / tắt, cấu hình mặc định | không | mọi lượt, cả 3 tình huống | Khi LLM thật lỗi, LLMService (ai-service/core/llm_service.py dòng 940-951) dùng dự phòng cục bộ (LLM_LOCAL_FALLBACK mặc định true, chỉ tắt khi có budget guard hoặc AI_EXECUTION_MODE=live_free_tier) và trả câu giữ chỗ 'Đoạn văn tự động bổ sung dựa trên hướng dẫn: ...'. Job báo completed, validation passed, giao diện hiện như một bản nháp AI và cho bấm Chấp nhận. Tác giả không được báo AI đang lỗi; mã AI_PROVIDER_UNAVAILABLE đã có trong writing_service.py nhưng bị bỏ qua. Có từ aa11632c (2026-09-19, Ephurin). Khi đặt LLM_LOCAL_FALLBACK=false (R11b) job thất bại đúng cách trong 3–11 giây, chương không đổi. |
| AI-P02 | Lỗi sản phẩm | UI-AI-08: Nhập bản thảo nối tiếp (Chương 4–5) vào truyện đã có Story Brain đang hoạt động | không | mọi lượt, cả Chrome và Edge | Trang Nhập bản thảo cho chọn và hiển thị 'Nối tiếp: Chương 4–5' với truyện đã kích hoạt Story Brain, rồi khi xác nhận thì dừng ở chương đầu: 'Lỗi khi tạo snapshot revision cho chương "Chương 4: …": Cannot create bootstrap snapshot for a novel with an active Story Brain baseline'. Kết quả 0/2 nhưng DB đã tạo chương 4 (có revision), chương 5 không được nhập: dữ liệu dở dang, thông báo kỹ thuật tiếng Anh. |
| AI-P03 | Lỗi sản phẩm | UI-AI-07 (đạt): kích hoạt Story Brain sau khi nhập bản thảo vào truyện mới | không | quan sát ở mọi lượt (test vẫn đạt vì đi hết luồng) | Mức thấp, về trải nghiệm. Sau khi nhập, trang Nhập bản thảo hiện 'Hàng đợi duyệt đề xuất Story Brain (0 nhóm) – Tất cả các đề xuất đối chiếu đã được duyệt! Bạn có thể kích hoạt baseline ngay bây giờ' và bật nút Kích hoạt, nhưng máy chủ từ chối (409 BASELINE_REVIEW_REQUIRED): đề xuất của các chương đã trích xuất chỉ hiện ở tab Chờ duyệt trong IDE. Tác giả phải sang IDE duyệt (một nhóm trở thành 'cũ' và phải loại), rồi quay lại đúng URL ?jobId=…&step=3 để kích hoạt; nút 'Kích hoạt bộ nhớ sau duyệt' trong IDE không hiện vì IDE không biết job do trang nhập tạo. Nguyên tắc tác giả quyết định vẫn được giữ: Story Brain không tự kích hoạt. |
| AI-E01 | Môi trường | p1_final stage web-assets và browser-review (fixture web/tests/helpers/p1-fixtures.mjs) | không | 2/2 lượt, cả 2 stage (409 BASELINE_REVIEW_REQUIRED, mỗi lượt 1 đề xuất chờ duyệt) | Fixture seed() kích hoạt baseline ngay sau bootstrap. Với --builtin-fake (theo yêu cầu; script mô tả cờ này là 'for Brainstorm acceptance (bridge-config only)', thêm ở f287b0f0 2026-11-13) LLM giả trong ai-service sinh đề xuất, nên máy chủ từ chối đúng thiết kế: 409 BASELINE_REVIEW_REQUIRED (quy tắc có từ aa11632c 2026-09-19). Ở cấu hình REPRODUCE.md mặc định (budget-gateway → fake-upstream) fixture không gặp đề xuất. Không phải lỗi sản phẩm: chính là nguyên tắc tác giả duyệt trước khi kích hoạt. |
| AI-T04 | Script test cũ | p1_final stage ai-postgres theo thứ tự REPRODUCE.md | không | 2/2 lượt (cả 2 lượt: 308 đạt, 18 bỏ qua, 142 lỗi) | Stage ai-postgres chạy pytest postgres_integration trên DB hồi quy chưa migrate (migration chỉ chạy ở backend-regression, đứng sau): 308 đạt, 142 lỗi 'relation "users" does not exist'. Bằng chứng gốc của nhóm (final-fe-acceptance/evidence/commands-and-exits.json, 2026-10-24) cũng có ai-postgres lần đầu exit 1, các lần sau đạt khi backend-regression đã chạy. Cùng bộ test này ở Đợt 1 (A2, DB đã migrate) đạt 445/462, chỉ còn AI-T01. |
| AI-N01 | Chưa triển khai | TC-AI-01, TC-AI-02, TC-AI-03 | — | không chạy | Ba ca này chưa có API trong backend và ai-service; theo yêu cầu không viết test giả. Không tính vào tỉ lệ đạt. |

### Bước tái hiện, đề xuất và bằng chứng

**AI-T01 (Script test cũ)**

- Tái hiện: Trong ai-service: tạo 1 DB ephurin_test_*, chạy migration backend và alembic upgrade head, đặt TEST_DATABASE_URL = AX01_TEST_DATABASE_URL = DB đó, chạy python -m pytest -o addopts= -m postgres_integration tests/test_entity_profile_remediation.py
- Đề xuất: Tệp của Ephurin, không tự sửa. Đề xuất: fixture chèn novels/chapters/chapter_revisions thuộc ACTOR với nội dung và content_hash khớp revision dùng để sinh, rồi thêm AX01_TEST_DATABASE_URL vào workflow p8-cutover để CI chạy nhóm này.
- Bằng chứng: dot1-lop-A/a2-ai-service-postgres-r*.xml; ai-service/infrastructure/postgres_narrative_repository.py dòng 2412-2473

**AI-T02 (Script test cũ)**

- Tái hiện: Chạy script với --backend-url/--ai-service-url/--db-url của một bộ máy tạm có ai-service; bước E2E-B1 trả 428.
- Đề xuất: Script đọc GET /chapters/:id lấy draftVersion rồi gửi expectedVersion trong PATCH, như IDE đang làm. Phần chấp nhận/từ chối bản nháp AI qua giao diện được kiểm riêng ở lớp C (Selenium).
- Bằng chứng: dot2-lop-B/b03-01b-r*/run.log; backend/src/modules/novels/chapters.service.ts dòng 189-192

**AI-T03 (Script test cũ)**

- Tái hiện: DATABASE_URL trỏ DB ephurin_test_* trống, chạy python scripts/ai_run_ctx_rd_01.py <thư mục>; xem legacy-smoke.json: preview_success true, generation_status failed.
- Đề xuất: Tệp của Ephurin, không tự sửa. Bổ sung novels/chapters/chapter_revisions thuộc actor của harness trước khi gọi start_generation.
- Bằng chứng: dot2-lop-B/b08-ctx-rd-01-r*/legacy-smoke.json, balanced-smoke.json, run.log

**AI-P01 (Lỗi sản phẩm)**

- Tái hiện: ai-service với LLM_PROVIDER=openai, LLM_BASE_URL trỏ một máy chủ trả 503 (hoặc treo, hoặc cổng đóng), không đặt LLM_LOCAL_FALLBACK; POST /api/v1/ai/writing/generations rồi GET /api/v1/ai/jobs/:id: status completed, draft là câu giữ chỗ.
- Đề xuất: Không tự sửa (mã của Ephurin, cần người phụ trách quyết định). Hướng sửa: mặc định LLM_LOCAL_FALLBACK=false ngoài môi trường test; nếu giữ dự phòng thì đánh dấu job (ví dụ validation_status=failed hoặc cờ degraded) và giao diện báo AI không khả dụng, không cho chấp nhận câu giữ chỗ.
- Bằng chứng: dot2-lop-B/r-robustness-r*/robustness.json (R11a, R11b), ai-service.log ('using local draft fallback')

**AI-P02 (Lỗi sản phẩm)**

- Tái hiện: Tác giả có truyện đã kích hoạt Story Brain (3 chương) → Sáng tác → Nhập bản thảo → tải tệp .txt có 'Chương 4: …' và 'Chương 5: …' → Xác nhận nhập 2 chương.
- Đề xuất: Không tự sửa. Hướng sửa: với truyện đã có baseline thì chặn ngay ở bước 1–2 (hoặc chuyển sang luồng thêm chương + phân tích tăng dần thay vì bootstrap), không tạo chương nào khi biết sẽ thất bại; thông báo tiếng Việt cho tác giả.
- Bằng chứng: dot3-lop-C/<trình duyệt>-r*/screenshots/*UI-AI-08*.png, selenium-evidence.json

**AI-P03 (Lỗi sản phẩm)**

- Tái hiện: Truyện mới → Nhập bản thảo 2 chương → Xác nhận → bấm Kích hoạt Story Brain Baseline: toast 'Chưa thể kích hoạt bộ nhớ: còn đề xuất … ở tab Chờ duyệt'.
- Đề xuất: Trang nhập hiển thị cùng hàng đợi mà máy chủ dùng để chặn (hoặc liên kết thẳng tới tab Chờ duyệt), và chỉ bật nút Kích hoạt khi máy chủ không còn đề xuất chờ duyệt; IDE nhận job đang chờ để hiện nút Kích hoạt.
- Bằng chứng: dot3-lop-C/<trình duyệt>-r*/selenium-evidence.json (UI-AI-07, cột actual)

**AI-E01 (Môi trường)**

- Tái hiện: p1_final_acceptance.py provision → bridge-config --builtin-fake → db-up → up → web-assets (hoặc browser-review): AssertionError ... baseline/activate 409 BASELINE_REVIEW_REQUIRED.
- Đề xuất: Chạy các stage trình duyệt không kèm --builtin-fake, hoặc cho fixture duyệt các nhóm đề xuất trước khi kích hoạt (tệp do trungtoto sửa gần nhất, 175409cc). Không tự sửa.
- Bằng chứng: dot4-p1-final/p1-final-r*/p1-web-assets.log, p1-browser-review.log

**AI-T04 (Script test cũ)**

- Tái hiện: Chạy các stage đúng thứ tự REPRODUCE.md trên project mới: ai-postgres trước backend-regression.
- Đề xuất: Đổi thứ tự trong REPRODUCE.md (backend-regression trước ai-postgres) hoặc để ai-postgres tự migrate DB hồi quy. Không tự sửa.
- Bằng chứng: dot4-p1-final/p1-final-r*/p1-ai-postgres.log

**AI-N01 (Chưa triển khai)**

- Tái hiện: —
- Đề xuất: Kiểm lại khi có API.
- Bằng chứng: features.csv (dòng TC-AI-01, TC-AI-02, TC-AI-03)


## Ghi chú, phần chưa kiểm được

### Môi trường chạy

- Git worktree tách rời tại origin/main `b460c2aae926aa6a7e3b8d1c7b6efde2c14b4269`, ở thư mục ngoài checkout dùng chung. Không đổi nhánh, không sửa gì trong checkout dùng chung.
- Cổng dùng: backend 4361–4399, web 5361–5399, ai-service 8361–8399. Không đụng 4000, 5173, 8000 (lúc chạy, 4000 và 5173 đang có dev server của session khác).
- MongoDB: `mongodb://[::1]:27017` (Docker). Trên máy có thêm một MongoDB 9.0 của Windows ở 127.0.0.1, nên phải chỉ rõ máy chủ.
- Python: `ephurin-test-venv`. Đã cài lại pytest 9.2.0, pytest-html, allure-pytest, selenium vào venv này ngày 2026-12-03, vì ứng dụng Claude ảo hoá AppData nên các lần cài trước chỉ có trong lớp ảo.

### Các lần thử bị huỷ do môi trường (bảng kết quả trong `_huy-moi-truong/`, không tính vào tỉ lệ đạt)

Trong repo chỉ giữ uns-*.csv và summary.json của các lần huỷ; log thô của chúng và thư mục llure-results của đợt 3 (tổng 505 tệp, 15 MB) được lưu ngoài repo, trong tệp nén AI-TEST-2026-12-03-log-tho.zip. Kết quả Selenium vẫn có trong pytest.log, selenium-evidence.json, báo cáo HTML và ảnh chụp.

1. Lần thử 1: pytest trong venv thật bị hỏng (`cannot import name '__version__' from '_pytest'`), A1 và A2 không chạy được (0 test). A3 backend đạt 117/117. Đã sửa venv rồi chạy lại.
2. Lần thử 2: A2 lượt 1 đạt 303/462, 149 lỗi đều do runner chưa chuẩn bị DB như CI: 142 lỗi `relation "users" does not exist` (thiếu migration backend), 7 lỗi `narrative.story_brains does not exist` (thiếu Alembic trên DB AX01). Runner đã bổ sung đúng các bước của `.github/workflows/p8-cutover.yml` và `p2-setup-provenance.yml`. DB tạm của lần dừng giữa chừng đã được xoá thủ công.
3. Lần thử 3: A2 lượt 1 đạt 445/462; 7 lỗi `relation "novels" does not exist` ở `test_entity_profile_remediation` vì DB `AX01_TEST_DATABASE_URL` mới có Alembic, chưa có migration backend. Runner bổ sung migration backend cho DB AX01. Lượt dừng ở A1 nên không còn DB tạm nào sót lại.
4. Lần thử 4: A2 lượt 1 đạt 445/462; 7 lỗi ở `test_entity_profile_remediation` (`WRITING_CONTEXT_AUTHORITY_DENIED`, `IndexError`) vì runner cho `AX01_TEST_DATABASE_URL` một DB riêng, trong khi `docs/author-experience/ax01/*/HANDOFF.md` yêu cầu nó trỏ cùng DB với `TEST_DATABASE_URL`. Runner sửa theo tài liệu; chỉ test migration có DB riêng. Lần chạy chính thức (dot1-lop-A) dùng cấu hình này; 7 lỗi còn lại được phân loại là Script test cũ (AI-T01).
5. Đợt 2, lần thử 1: B02 và B03 dừng ở bước migrate của bộ máy tạm (`JWT_ACCESS_SECRET` thiếu) vì worktree không có `backend/.env`. Wrapper tự sinh secret cho mỗi bộ máy và nạp mặc định từ `backend/.env.example` (biến của tiến trình luôn được ưu tiên, nên DB vẫn là DB tạm). Đã chạy thử khởi động một bộ máy (`scripts/ai_stack_smoke.py`) trước khi chạy lại.
6. Đợt 2, lần thử 2: B02 và B04 lỗi `REVISION_NOT_FOUND` / outbox không hoàn tất vì wrapper đặt `PLATFORM_API_BASE_URL` của ai-service là `.../api/v1`, trong khi ai-service tự nối `/internal/v1/revisions/...` và `docker-compose.yml` dùng gốc backend (`http://backend:4000`). Đã sửa theo docker-compose. Lần dừng để sót DB `ephurin_test_aib0502b_e3a739c71712` (PG + Mongo), đã xoá đúng DB đó. Trước khi chạy chính thức, chạy khô B02–B04 một lượt vào thư mục tạm ngoài bằng chứng.
7. Đợt 2, lần thử 3 (dừng ở lượt 2): lượt 1 cho kết quả như bản chính thức, riêng R10 lỗi do runner gửi `expectedVersion=1` cho chương chưa có bản nháp (backend coi là 0, trả 409) — lỗi của runner, không phải sản phẩm (Copilot vẫn trả đúng AI_001 ở cả 3 tình huống). Đã sửa runner, xoá DB `ephurin_test_aib0201a_191328bf6a0f` của lượt bị dừng, chạy lại cả đợt.
8. Đợt 3, lần thử 1 (chạy đủ 2 lượt × 2 trình duyệt, fingerprint không đổi): kết quả như bản chính thức, riêng UI-AI-07 trên Edge lỗi cả 2 lượt vì một thông báo nổi (`sc-toast`) che nút Kích hoạt (`element click intercepted`) — lỗi thời điểm của test mới viết, không phải sản phẩm. Test được sửa để đóng/đợi thông báo trước khi bấm (như người dùng); chạy lại cả đợt 3.
9. Đợt 4, lần thử 1: cả 2 lượt dừng ở stage `db-up` (`No module named alembic`): `p1_final_acceptance.py` gọi `python` trần, Windows tìm nó cạnh trình thông dịch cha (Python gốc của uv) trước PATH. Runner đặt PYTHONPATH tới site-packages của venv test (không sửa script của nhóm). Container và volume của 2 project đã được xoá (kiểm tra `docker ps -a`, `docker volume ls`: không còn).

Lần chạy chính thức đợt 4 (dot4-p1-final, 2 lượt): sau mỗi lượt runner chạy `cleanup-owned` rồi `docker compose -p <project> down -v --remove-orphans` chỉ cho project của lượt đó; sau đợt kiểm tra `docker ps -a`, `docker volume ls`, `docker network ls`: không còn tài nguyên `codex-p1-final-*`.

### Test không chạy và lý do

- `tests/test_plan_edit_postgres.py::test_plan_migration_up_down_isolated_database` và 5 test trong `tests/test_revision_provenance_timestamp_migration.py`: tự tạo DB tạm tên `p203_migration_*` và `schema_drift_test_*` (không có tiền tố `ephurin_test_`), trái quy tắc an toàn của đợt kiểm thử. Có thể chạy nếu được chấp nhận ngoại lệ.
- `tests/test_writing_cursor_postgres.py`: cần `CURSOR_POSTGRES_CONTROL_URL` trỏ vào DB điều khiển `postgres`; quy tắc an toàn không cho đặt biến DB ngoài `ephurin_test_*`, nên lớp test tự bỏ qua.
- `backend/src/modules/ai/*.live.test.ts` (4 tệp): cần LLM thật, để cho lớp D.
- Lớp D (Gemini thật): chưa chạy vì chưa có tệp `.env.demo` chứa khoá. Toàn bộ kết quả trong báo cáo này dùng LLM giả (fake) hoặc máy chủ LLM giả lập (stub 503/treo/tắt); chất lượng văn bản AI thật chưa được đánh giá.
- TC-AI-01, TC-AI-02, TC-AI-03: chưa triển khai (không có API).
- Giao diện chưa có test Selenium (lớp C) nhưng đã được kiểm qua API ở lớp B: Copilot "Hỏi AI về vùng chọn" (R10), Brainstorm (chỉ R06 phân quyền và pytest lớp A), thiết lập ban đầu (B04), story plans (B05), bộ điều khiển tự động (B06).
- p1_final chỉ chạy 2 lượt (theo yêu cầu điều chỉnh), với `--builtin-fake`.

### Có sẵn từ trước, không do đợt này tạo

- DB `ephurin_test_admin_backend_1795773219004` (từ khoảng 2026-11-28) đã có trước khi chạy; không xoá vì không phải của đợt này.


## Tệp

- `runs.csv`: mỗi lần chạy một dòng.
- `features.csv`: tính năng × lớp × số lần chạy × tỉ lệ đạt.
- `issues.csv`: lỗi đã phân loại (Lỗi sản phẩm / Script test cũ / Môi trường / Chưa triển khai).
- `dot*/`: log, JUnit XML, `summary.json` (SHA, fingerprint, DB tạm).
