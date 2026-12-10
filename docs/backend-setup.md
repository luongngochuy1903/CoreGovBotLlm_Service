# Cài đặt GovBot Core cho backend

Các lệnh dưới đây dùng Bash. Sau khi clone, mở terminal tại thư mục gốc của `CoreGovBotLlm_Service`, nơi có `pyproject.toml`. Cần Python 3.12 trở lên có `venv` và `pip`.

## 1. Cài dependencies

```bash
python3 --version
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[test]'
```

Nếu `python3` trỏ tới bản cũ hơn 3.12, dùng `python3.12 -m venv .venv` hoặc chỉ định trình thông dịch Python tương ứng.

## 2. Tạo cấu hình local

```bash
test -f .env || cp .env.example .env
.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(32))'
```

Mở `.env`, thay giá trị mẫu của `GOVBOT_SERVICE_KEY` bằng chuỗi vừa tạo và điền `GOVBOT_LLM_API_KEY` nếu cần thử hội thoại với model thật. File `.env` đã được Git bỏ qua. Biến đã được export trong shell có ưu tiên hơn giá trị trong `.env`.

| Biến | Cách cấu hình |
| --- | --- |
| `GOVBOT_SERVICE_KEY` | Bắt buộc để khởi động. Backend gọi Core dùng cùng giá trị này trong header `Authorization: Bearer <key>`. |
| `GOVBOT_LLM_API_KEY` | Cần cho lượt chat gọi model. Có thể dùng `OPENROUTER_API_KEY` làm biến dự phòng. |
| `GOVBOT_LLM_BASE_URL` | Mặc định `https://openrouter.ai/api/v1`. Khi đổi nhà cung cấp, nhập base URL. Core tự nối `/chat/completions`. |
| `GOVBOT_LLM_MODEL` | Mặc định theo mã nguồn là `google/gemini-3.1-flash-lite`. Có thể đặt model ID khác mà nhà cung cấp hỗ trợ. |
| `GOVBOT_SESSION_DB` | Mặc định `govbot.sqlite3` tại thư mục chạy lệnh. Nếu đổi đường dẫn, thư mục cha phải tồn tại và tiến trình phải có quyền ghi. |

## 3. Khởi động và kiểm tra

Chạy từ thư mục gốc để Core đọc đúng file `.env`.

```bash
.venv/bin/python -m uvicorn govbot.app:app --host 127.0.0.1 --port 8010
```

Mở terminal thứ hai và kiểm tra service. Kết quả mong đợi là `{"status":"ok"}`.

```bash
curl --fail --silent --show-error http://127.0.0.1:8010/health
```

Để xác minh backend có thể mở phiên, thay `YOUR_SERVICE_KEY` bằng giá trị `GOVBOT_SERVICE_KEY` đã cấu hình. Phản hồi thành công chứa `sessionId` và `ruleVersion`.

```bash
curl --fail-with-body http://127.0.0.1:8010/api/v1/init \
  -H 'Authorization: Bearer YOUR_SERVICE_KEY' \
  -H 'Content-Type: application/json' \
  --data '{"tenantId":"local-dev","formSchemaSummary":{"forms":[{"id":"profile","fields":["full_name"]}]}}'
```

Hai bước kiểm tra trên chạy được khi chưa có API key của nhà cung cấp model. Xem Swagger UI tại `http://127.0.0.1:8010/docs`. Khi tích hợp, backend gọi `/api/v1/init` trước, rồi gửi `sessionId` cùng tin nhắn, context và `requiredOutputSchema` tới `/api/v1/chat`. Giữ `GOVBOT_SERVICE_KEY` ở backend.

## 4. Chạy kiểm thử

```bash
.venv/bin/python -m pytest -q
```

Bộ kiểm thử giả lập nhà cung cấp model. Ca tích hợp MockApp cần checkout `MockAppForGovBot_Service` nằm cạnh repo này và cài thêm dependencies bằng `.venv/bin/python -m pip install -r ../MockAppForGovBot_Service/requirements.txt`.

Xem hợp đồng request/response, mã lỗi và cách chạy demo với model thật trong [tài liệu GovBot Core AI](core-ai.vi.md).

## Hội thoại đa quy trình

Khởi động Core như trên và chạy `python -m scripts.conversation_demo` từ thư mục service.
Demo gọi API thật của Core và dùng backend trong bộ nhớ cho hai quy trình. Hãy thử “Có những quy trình nào?”, “Tôi muốn kê khai Đảng viên”, cung cấp họ tên, xác nhận ghi và yêu cầu “Xem lại thông tin đã điền”.

Gateway khởi tạo phiên bằng `conversation.description` và `conversation.workflows` trong payload init. Mỗi workflow có `id`, `name`, `description` và danh sách `aliases` tùy chọn. Gateway chỉ gửi quy trình người dùng được phép truy cập. Caller một form tiếp tục dùng `formSchemaSummary`. Xem payload và schema đầu ra mẫu trong `scripts/conversation_demo.py`.

Ở mỗi lượt gateway gửi `input.context`. Trước khi mở phiếu dùng object rỗng. Với phiếu đang mở gửi `workflowId`, `draftId`, `currentValues` và `missingRequired` của đúng phiếu. Gateway xử lý các action theo thứ tự, kiểm tra quyền và chống ghi lặp theo `actionId`. Với `requiresConfirm: true` phải lấy xác nhận trước khi chuyển phiếu hoặc ghi dữ liệu.

| Action | Gateway thực hiện | Kết quả |
|---|---|---|
| open_workflow | Mở phiếu nháp theo workflowId | Thành công trả draftId, form gồm id và fields, cùng context của phiếu mới |
| fill_fields | Kiểm tra và ghi các items trong block field_proposal vào đúng phiếu | Trả draftId, fieldErrors nếu có và context sau khi ghi |
| show_summary | Đọc phiếu và hiển thị bảng nhãn–giá trị đã lưu trên UI | Trả draftId và context hiện tại |

Gửi kết quả qua `input.event = "action_result"`, `input.result` chứa `ok`, `actionId`, `workflowId` cùng các trường theo bảng. Nếu người dùng hủy hoặc thao tác thất bại, gửi `ok: false`. Gateway hoàn tất hoặc hủy action trước khi thực thi action mới. Core trả 409 khi nhận kết quả của action cũ hoặc context sai phiếu. Khi timeout sau khi ghi, gateway đối chiếu trạng thái theo actionId trước khi thử lại.
