# GovBot Core AI · Kê khai hồ sơ bằng văn bản

Bản 0.1 xử lý một biểu mẫu trong mỗi phiên. Người dùng có thể cung cấp nhiều trường trong một câu, sửa giá trị đã có hoặc trả lời câu hỏi bổ sung. Core trả đề xuất để người dùng xem lại. Ứng dụng chủ giữ bản nháp chính thức và quyết định việc ghi dữ liệu.

## Một lượt kê khai đi qua hệ thống như thế nào?

```mermaid
sequenceDiagram
    actor U as Người dùng
    participant G as Widget và gateway
    participant C as Core AI
    participant L as API model
    participant H as Backend ứng dụng chủ
    G->>H: Lấy schema và phiếu của người đang đăng nhập
    G->>C: POST /api/v1/init với schema, rules, catalogue
    C-->>G: sessionId và ruleVersion
    U->>G: Tôi tên là Nguyễn Minh An, sinh ngày 12/03/1985
    G->>C: POST /api/v1/chat với tin nhắn, context và requiredOutputSchema
    C->>L: Tin nhắn, mô tả trường và khóa trường vừa hỏi
    L-->>C: Các giá trị cùng đoạn văn bản làm bằng chứng
    C-->>G: field_proposal, confirm và fill_fields có requiresConfirm
    G-->>U: Hiện đề xuất để kiểm tra
    U->>G: Đồng ý
    G->>H: Áp dụng thay đổi bằng phiên người dùng
    H-->>G: Giá trị hiện tại và lỗi nghiệp vụ
    G->>C: chat với event action_result và context mới
    C-->>G: Thông báo kết quả và hỏi phần còn thiếu
```

**Các thành phần.** FastAPI cung cấp HTTP API. Pydantic kiểm tra request và JSON trích xuất. LangGraph điều phối hai nhánh trong một lượt. Nhánh tin nhắn gọi model một lần qua HTTPX, sau đó lọc và dựng phản hồi. Nhánh kết quả thao tác dựng phản hồi trực tiếp từ kết quả backend. JSON Schema Draft 2020-12 kiểm tra toàn bộ phần `output` trước khi trả về. Mã nguồn nằm trong [govbot/](../govbot/).

**Phiên.** SQLite lưu cấu hình biểu mẫu, tenant, phiên bản lượt và khóa của tối đa ba trường vừa hỏi. Lượt sau dùng các khóa này để hiểu câu trả lời ngắn. SQLite chỉ ghi trạng thái sau khi đầu ra hợp lệ. Hai lượt cùng đọc một phiên bản sẽ có tối đa một lượt ghi thành công. Phiên hết hạn sau 24 giờ kể từ lúc khởi tạo và được dọn khi tạo phiên mới. Gateway gửi giá trị chính thức cùng danh sách trường thiếu ở mỗi lượt. Core không lưu nguyên văn hội thoại hay phiếu vào SQLite.

**Giá trị đề xuất.** Core lọc theo khóa đã đăng ký, bằng chứng trong tin nhắn, kiểu trường, danh sách lựa chọn cố định, độ dài và mẫu định dạng khi schema cung cấp. Với trường ngày, core đối chiếu ngày từ bằng chứng với giá trị ISO. Giá trị trùng phiếu hiện tại được bỏ qua. Backend chủ vẫn phải kiểm tra quyền, lựa chọn phụ thuộc, tuổi, điều kiện chéo và trạng thái phiếu. Việc người dùng xác nhận thuộc widget. API lưu nháp hiện có của MockApp có thể lưu giá trị rồi trả lỗi, nên khi nối dữ liệu thật cần tích hợp bước kiểm tra nghiệp vụ trước khi ghi.

## Hợp đồng với gateway

Cả hai API dùng `Authorization: Bearer <GOVBOT_SERVICE_KEY>` giữa hai dịch vụ. Gateway phải gắn `sessionId` với tenant và người dùng đã xác thực, che dữ liệu nhạy cảm trước khi gửi tin nhắn và giữ khóa dịch vụ ở backend. Core chuyển nội dung tin nhắn, quy tắc và mô tả trường tới nhà cung cấp model. Giá trị hiện có của hồ sơ chỉ dùng để so sánh tại core.

| Endpoint | Dữ liệu gửi | Dữ liệu nhận |
|---|---|---|
| `POST /api/v1/init` | `tenantId`, `formSchemaSummary.forms` chứa một form với `id` và `fields`. Có thể gửi `locale`, `rules`, `outputCatalogue`. | `sessionId`, `ruleVersion` |
| `POST /api/v1/chat` | `sessionId`, `input.userMessage`, `input.context` và `requiredOutputSchema`. Context chứa `currentValues` và `missingRequired`. | `output.blocks`, `output.actions` nếu schema cho phép, `usage.inputTokens`, `usage.outputTokens` |
| `POST /api/v1/chat` sau một thao tác | Cùng phiên và schema. Trong `input` gửi `event: "action_result"`, `result: {"ok":true,"fieldErrors":{}}` và context vừa đọc lại. Khi lỗi, gửi `ok: false` và các lỗi theo khóa trường. | Thông báo thành công hoặc lỗi và câu hỏi tiếp theo |
| `GET /health` | Không cần khóa | Trạng thái tiến trình |

Dùng mô tả trường đầy đủ, ví dụ `{"key":"dob","type":"date","label":"Ngày sinh"}`, để bật chuẩn hóa và kiểm tra theo kiểu. Nếu chỉ truyền tên khóa, core xem trường đó là text. Bản này hỗ trợ trường văn bản, ngày, và lựa chọn đơn. Gateway chọn các trường phù hợp với màn hình và tính `missingRequired` từ schema nghiệp vụ. Màn hình hồ sơ có nhiều bước vẫn có thể gửi các trường đơn qua cùng contract. OCR, giọng nói, bản ghi dạng danh sách và luồng nộp hồ sơ cuối là các giai đoạn tiếp theo.

Gateway cần cho phép các block `text`, `question`, `field_proposal`, `confirm` và hành động `fill_fields` cho luồng demo. Schema trả về không tương thích sẽ nhận 422. API trả 401 khi sai khóa, 404 khi phiên hết hạn hoặc không tồn tại, 409 khi có lượt cạnh tranh, 502 khi model trả dữ liệu lỗi, 503 khi thiếu cấu hình hoặc nhà cung cấp quá tải và 504 khi hết thời gian chờ. Khi nhận 409, đọc lại phiếu trước khi gửi lượt mới. Swagger UI ở `/docs` và [script demo](../scripts/demo.py) có request cụ thể.

## Chạy một ca thực tế với API inference

Các lệnh dưới đây dùng Bash, Python 3.12 và dữ liệu giả. Mở ba terminal từ thư mục workspace chứa hai service.

**1. Terminal chạy MockApp.** Chỉ định SQLite riêng để tạo dữ liệu demo và giữ phiếu hiện có của bạn an toàn.

```bash
cd MockAppForGovBot_Service
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
export APP_DB_URL="sqlite:///$(mktemp -d)/demo.sqlite3"
.venv/bin/python -m uvicorn backend.main:app --port 8000
```

**2. Terminal chạy core.** Model mặc định trong code là `google/gemini-3.1-flash-lite` qua OpenRouter. Sao chép `.env.example` thành `.env` nếu chưa có. Mở file `.env` trong thư mục core và điền `GOVBOT_LLM_API_KEY` cùng một giá trị riêng cho `GOVBOT_SERVICE_KEY`. Gateway và script demo dùng khóa dịch vụ này để gọi core. Git bỏ qua file `.env`.

Core tự đọc `.env` khi khởi động từ thư mục bên dưới. Biến có sẵn trong môi trường ưu tiên hơn giá trị trong file. Khi đổi nhà cung cấp, có thể đặt thêm `GOVBOT_LLM_BASE_URL` và `GOVBOT_LLM_MODEL` trong file. Adapter nối thêm `/chat/completions` vào base URL. [Tài liệu API OpenRouter](https://openrouter.ai/docs/api/reference/overview)

```bash
cd CoreGovBotLlm_Service
python3.12 -m venv .venv
.venv/bin/python -m pip install -e '.[test]'
test -f .env || cp .env.example .env
# Điền các khóa vào .env trước khi khởi động.
.venv/bin/python -m uvicorn govbot.app:app --port 8010
```

**3. Terminal chạy ca kê khai.** Script đóng vai gateway và widget. Nó đăng nhập MockApp bằng tài khoản demo `moi`, đọc schema thật từ `/api/form-schema`, lấy dữ liệu hiện tại rồi gửi câu “Tôi tên là Nguyễn Minh An, sinh ngày 12/03/1985.”

```bash
cd CoreGovBotLlm_Service
.venv/bin/python scripts/demo.py
```

Trên database mới, kết quả mong đợi là hai đề xuất `full_name = Nguyễn Minh An` và `dob = 1985-03-12`. Nhấn Enter để chỉ xem, hoặc nhập `y` để tạo/cập nhật phiếu nháp bằng API MockApp. Script đối chiếu chính xác hai giá trị mẫu trước khi cho phép ghi. Core nhận kết quả rồi hỏi số điện thoại nếu trường này còn trống. Mở `http://127.0.0.1:8000`, đăng nhập `moi` với mật khẩu demo `123456`, mở phiếu nháp để kiểm tra. Chạy lại với cùng phiếu sẽ chỉ đề xuất các giá trị khác hiện tại.

## Kiểm thử và phạm vi đã xác minh

Đã build wheel và source distribution của phiên bản 0.1.0 bằng `uv build`. Ba ca kiểm thử đã chạy thành công, gồm ca lưu và đọc lại phiếu qua MockApp. Môi trường kiểm thử dùng HTTP trong tiến trình và không có API key inference. Kết nối tới OpenRouter thật cần được kiểm chứng bằng ca ở trên với model và khóa của bạn.

```bash
cd CoreGovBotLlm_Service
.venv/bin/python -m pytest -q
```

Các test dùng HTTP transport giả lập cho nhà cung cấp. Ca tích hợp tùy chọn cần checkout MockApp nằm cạnh core và các dependency MockApp trong môi trường chạy pytest (`.venv/bin/python -m pip install -r ../MockAppForGovBot_Service/requirements.txt`). Nó gọi cả hai ứng dụng FastAPI trong tiến trình, dùng SQLite tạm, đi qua đăng nhập, đọc form, xác nhận, ghi nháp và đọc lại hai trường. Các ca khác kiểm tra mở lại phiên, loại đề xuất thiếu bằng chứng, schema không phù hợp, sai khóa, phiên lạ, timeout và JSON lỗi. Bộ test không đo chất lượng model. Khi chạy script với hai server và API key của bạn, kết quả phụ thuộc model đã chọn.

Trong workspace hiện tại, widget và gateway mới có tài liệu thiết kế. Demo dùng hai backend thật và thay thế phần giao diện xác nhận bằng lời nhắc tại terminal. [Hợp đồng tích hợp của GovBot](../../DropInGovBot_Service/docs/sequence-diagram.md)
