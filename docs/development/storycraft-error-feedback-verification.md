# Kiểm thử thông báo lỗi StoryCraft

## Chạy local

Từ gốc repository, dùng Mailpit và cấu hình AI giả lập cho lượt kiểm tra.

```powershell
$env:LLM_PROVIDER = 'fake'
$env:EMBEDDING_PROVIDER = 'none'
$env:SMTP_URL = 'smtp://mailpit:1025'
$env:SMTP_FROM = 'StoryCraft <storycraft@local.invalid>'
$env:SMTP_SECURE = 'false'
docker compose config --quiet
docker compose --profile dev-mail up -d --build ai-service backend web mailpit
docker compose ps
docker compose logs --tail=40 ai-service backend web
```

Mở [StoryCraft](http://localhost:8080) và [Mailpit](http://localhost:8026). Kiểm tra [health qua web](http://localhost:8080/api/v1/health), [backend](http://localhost:4000/api/v1/health) và [AI service](http://localhost:8000/health) trả HTTP 200.

## Các ca cần quan sát

| Luồng | Kết quả cần thấy |
|---|---|
| Đăng nhập và xác nhận email | Trường bắt buộc có thông báo tại chỗ. Thông tin đăng nhập sai có một lỗi form trung tính. Mã sai có lỗi cạnh ô nhập, mã từ Mailpit hoàn tất đăng ký. |
| Lưu bản thảo | Mất kết nối giữ nội dung và chưa báo đã lưu. Khi kết nối trở lại, máy chủ xác nhận bản đúng trước khi hiện “Đã lưu”. Xung đột giữ bản đang viết và cho phép đối chiếu. |
| Đọc và mở khóa chương | Chương cần mở khóa hiển thị giao diện mở khóa. Chỉ thiếu xu đã xác nhận mới có hướng dẫn mở ví. Kết quả thanh toán còn chờ dẫn về lịch sử ví. |
| Kiểm duyệt | Moderator chỉ thấy thao tác được cấp. Thiếu lý do báo ở field. Hồ sơ đã được xử lý hướng dẫn tải lại và giữ lý do đang nhập. |
| Tác vụ AI | Job thất bại trong phản hồi HTTP 200 có một thông báo tiếng Việt, giữ bản thảo và cho phép tiếp tục làm việc. |

Dùng dữ liệu demo hoặc tài khoản cục bộ dành riêng cho kiểm thử. Với mobile, lấy địa chỉ LAN của máy chạy Docker và làm theo [hướng dẫn Expo](../../mobile/README.md). Kiểm tra thêm focus, khả năng đọc lỗi bằng TalkBack hoặc VoiceOver và giao diện sáng/tối trên thiết bị.

## Lệnh hồi quy

```powershell
npm run test:error-feedback --prefix web
npm run test:auth-landing --prefix web
npm run test:p2-06b --prefix web
npm run test:p2-ux05 --prefix web
npm run test:ai-draft-panel --prefix web
npm run typecheck --prefix mobile
npm test --prefix mobile
docker compose exec -T ai-service python -m pytest -q tests/test_state_projection_routes.py tests/test_p1_memory_entity_hitl.py tests/test_live_retest3_fixes.py
```

Reader acceptance chạy từ commit sạch. Workflow tự cấu hình Postgres, MongoDB và trình duyệt cho các test liên quan. [Reader acceptance](../../.github/workflows/reader-acceptance.yml)
