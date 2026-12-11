# Workflow chatbot với LangGraph

Tài liệu mô tả ý tưởng và đối chiếu với mã nguồn hiện tại của Core Gov Bot. Mục tiêu là hỗ trợ người dùng tìm quy trình, mở phiếu nháp, cung cấp thông tin bằng hội thoại, xác nhận điền và xem lại phiếu. Phạm vi v1 dừng ở phiếu nháp; chưa có bước nộp hồ sơ trong workflow này.

## 1. Tổng quan pipeline

Nguyên tắc chính: LLM hiểu ngôn ngữ và đề xuất; Core kiểm tra và điều phối; ứng dụng/backend thực thi nghiệp vụ và giữ dữ liệu chính thức. Một câu trả lời của model không phải bằng chứng rằng dữ liệu đã được lưu.

```mermaid
flowchart TD
    U[Người dùng / Widget] --> G[Gateway: xác thực, context, hiển thị]
    G --> API[Core API: kiểm tra request và đọc phiên]
    API --> MODE{Cấu hình phiên}
    MODE -->|Có conversation| ROUTE[Điều phối hội thoại và nhận diện intent]
    MODE -->|Chỉ có formSchemaSummary| FORM[LangGraph điền form]
    ROUTE -->|fill và có phiếu| FORM
    ROUTE -->|answer / clarify| REPLY[Trả lời hoặc hỏi làm rõ]
    ROUTE -->|open / summary| ACTION[Đề nghị ứng dụng thực hiện action]
    FORM --> OUT[blocks và actions]
    REPLY --> OUT
    ACTION --> OUT
    OUT --> VALID[Kiểm tra requiredOutputSchema]
    VALID --> SAVE[Lưu focus, memory và tăng version]
    SAVE --> G
    G -->|Action được phép thực thi; xác nhận nếu yêu cầu| B[Backend nghiệp vụ]
    B -->|Kết quả và context mới| G
    G -->|Lượt action_result tiếp theo| API
```

Pipeline có hai chế độ:

| Chế độ | Cấu hình đầu vào | Cách chạy |
|---|---|---|
| Một form | `formSchemaSummary` với đúng một form | Gọi trực tiếp graph điền form |
| Hội thoại đa quy trình | `conversation.description` và `conversation.workflows` | Nhận diện intent; chỉ gọi graph khi điền phiếu đang mở |

Nếu cấu hình cả hai, API ưu tiên nhánh `conversation`. Danh mục quy trình của phiên chứa ID, tên, bí danh và mô tả. Schema chi tiết của phiếu trong chế độ đa quy trình đến từ kết quả `open_workflow` thành công.


## 2. Trạng thái và dữ liệu chạy xuyên pipeline

| Dữ liệu | Nội dung và vai trò |
|---|---|
| `session` | Cấu hình tenant, locale, rules, form/danh mục và các loại block được phép |
| `chat` | Tin nhắn hoặc event, context hiện tại và schema đầu ra caller yêu cầu |
| `fields` | Dictionary schema trường theo key, phục vụ extractor và kiểm tra |
| `focus` | Các key vừa được hỏi, giúp hiểu câu trả lời ngắn ở lượt sau |
| `proposals` | Giá trị hợp lệ, khác giá trị hiện có; mới chỉ là đề xuất |
| `usage` | Số token đầu vào/đầu ra của các lần gọi model |
| `output` | Các `blocks` để hiển thị và `actions` đề nghị thực thi |
| `memory.active` | Quy trình, phiếu đang mở và schema trường của phiếu |
| `memory.pending` | Một action đang chờ kết quả, kèm ID đối chiếu |
| `memory.discussion` | Câu trả lời gần nhất của nhánh answer/clarify |

`State` của LangGraph tồn tại cho lần `ainvoke`. SQLite lưu cấu hình phiên, focus, conversation memory và version giữa các request; graph không cấu hình checkpointer. Đây không phải bộ nhớ toàn bộ lịch sử chat. `currentValues` và `missingRequired` do caller gửi trong context; Core không tự tính lại tính đầy đủ của phiếu từ lịch sử.

## 3. Chi tiết từng bước logic của pipeline

### 3.1. Khởi tạo phiên — `/api/v1/init`

API kiểm tra Bearer service key và hợp đồng Pydantic. Với form có sẵn, Core lập chỉ mục trường và từ chối key trùng. Core tạo `sessionId`, lưu cấu hình với focus rỗng và thời hạn 24 giờ. Phiên đa quy trình có thể bắt đầu khi chưa mở phiếu.

Danh mục được gửi vào phiên là ngữ cảnh để bot tư vấn, không thay thế kiểm tra quyền của backend tại thời điểm thực thi. Theo định hướng tích hợp trong `fix_workflow.md`, backend quản lý danh mục, Gateway lấy danh mục đã lọc quyền và gửi Core.

### 3.2. Tiếp nhận lượt chat — `/api/v1/chat`

Một lượt là một trong hai loại:

- Tin nhắn: có `userMessage` không rỗng, không có `result`.
- Phản hồi ứng dụng: `event = action_result`, có `result`, không có `userMessage`.

API đọc phiên chưa hết hạn, kiểm tra định nghĩa `requiredOutputSchema`, rồi chọn chế độ xử lý. Hợp đồng hiện không nhận attachment: danh sách `attachments` có độ dài tối đa bằng 0.

### 3.3. Xử lý event từ ứng dụng

Trong chế độ hội thoại, event đi thẳng vào nhánh xử lý kết quả, không gọi model nhận diện intent. `actionId`, `workflowId` và `draftId` khi action có draft phải khớp với `pending`; sai trả 409 `unexpected_action_result`.

| Action trước đó | Khi backend báo thành công |
|---|---|
| `open_workflow` | Bắt buộc có form và draftId; lập chỉ mục schema, kiểm tra context rồi đặt phiếu active và hỏi trường thiếu |
| `fill_fields` | Kiểm tra context đúng phiếu, thông báo đã điền và hỏi tiếp |
| `show_summary` | Kiểm tra context, thông báo ứng dụng đã hiển thị tổng hợp |

Nếu backend báo lỗi, bot thông báo thao tác chưa hoàn tất và nêu nhãn các trường lỗi nhận biết được. Pending được xóa trong memory xử lý; memory chỉ được ghi bền khi request hoàn tất các bước kiểm tra đầu ra và cập nhật phiên.

### 3.4. Nhận diện ý định — `provider.decide`

Chỉ chạy với tin nhắn trong chế độ hội thoại. Model nhận metadata quy trình, locale, rules, schema phiếu đang mở, ID quy trình active, focus và câu trả lời trước. Đầu ra phải qua model Pydantic `Decision`.

| Intent | Điều kiện và đường xử lý |
|---|---|
| `answer` | Có reply: trả lời theo metadata và lưu discussion |
| `clarify` | Có reply: hỏi làm rõ và lưu discussion |
| `open` | workflowId thuộc danh mục: mở phiếu hoặc hỏi tiếp nếu đã mở đúng quy trình |
| `fill` | Có active: gọi graph trích xuất/soạn phản hồi |
| `summary` | Có active: tạo `show_summary`; chưa có active: mời chọn quy trình |
| Trường hợp còn lại | Hỏi người dùng chọn quy trình trong danh mục |

Nếu đã có active, context gửi lên phải đúng cặp workflowId/draftId trước khi nhận diện intent. Khi chuyển sang quy trình khác, action `open_workflow` có `requiresConfirm = true`. Mở lần đầu có giá trị false. Core chỉ tạo action mới khi không còn pending; nếu nhánh cần tạo action gặp pending, trả 409 `previous_action_pending`. Điều này không đồng nghĩa mọi tin nhắn đều bị khóa khi đang chờ action.

### 3.5. Phát action và vòng thực thi ngoài Core

`action()` tạo ID ngẫu nhiên, gắn workflowId, draftId nếu có, lưu pending và thêm action vào output. Core không trực tiếp ghi trường nghiệp vụ. Gateway/ứng dụng cần hiển thị xác nhận khi action yêu cầu, thực thi ở backend và gửi event kết quả kèm context mới.

`field_proposal.items` chứa các giá trị đề xuất; action `fill_fields` trong chế độ hội thoại chứa thông tin định danh thao tác và phiếu. Lớp tích hợp cần giữ liên kết giữa đề xuất hiển thị và action để thực thi đúng bộ giá trị đã được xác nhận.

### 3.6. Kiểm tra output và lưu phiên

Core kiểm tra output bằng JSON Schema caller cung cấp. Nếu actions rỗng và envelope ban đầu không hợp lệ, Core thử envelope chỉ có blocks. Actions không rỗng không bị tự bỏ để khớp schema. Không tương thích trả 422; schema tham chiếu không giải được cũng trả 422.

Sau đó Core cập nhật focus và conversation memory bằng điều kiện version cũ và thời hạn phiên. Nếu request khác đã cập nhật phiên, trả 409 `session_changed_refresh_context`. Cơ chế này bảo vệ trạng thái lưu; không ngăn hai request đồng thời cùng gọi LLM trước khi một request bị từ chối lúc ghi.

## 4. Graph điền form: từng node và edge thực tế

```mermaid
flowchart LR
    START((START)) --> CHECK{input.event có giá trị?}
    CHECK -->|Không| EXTRACT[extract]
    CHECK -->|Có| COMPOSE[compose]
    EXTRACT --> COMPOSE
    COMPOSE --> END((END))
```

`CHECK` là biểu diễn trực quan của hàm routing trên conditional edge từ START, không phải node đã đăng ký. Trong hội thoại đa quy trình, graph được gọi ở nhánh fill của tin nhắn; event do `converse` xử lý bên ngoài. Đường event trong graph phục vụ chế độ form trực tiếp.

### 4.1. Node `extract`

**Đầu vào:** session, chat, fields, focus. **Đầu ra cập nhật state:** proposals và usage.

1. Gọi `provider.extract` với tin nhắn, schema và các trường vừa hỏi.
2. Model trả các candidate gồm `field_key`, `value`, `evidence`; Pydantic kiểm tra cấu trúc, tối đa 64 candidate.
3. Bỏ candidate có key ngoài schema hoặc không vượt qua `grounded()`.
4. Gom theo key; nếu nhiều candidate hợp lệ cùng key, candidate sau ghi đè candidate trước.
5. Bỏ giá trị trùng `context.currentValues`; tạo proposal có `source = text`.

Các điều kiện grounding hiện thực:

| Loại trường | Kiểm tra |
|---|---|
| Mọi loại | Evidence phải xuất hiện nguyên văn trong tin nhắn; value không chỉ chứa khoảng trắng |
| `date` | Value là ngày ISO; evidence sau trim khớp ngày theo `dd/mm/yyyy`, `dd-mm-yyyy` hoặc `yyyy-mm-dd`; kiểm tra `notFuture` nếu bật |
| `text`, `textarea`, `select`, `radio`, `email`, `tel` | Value nằm trong evidence; thỏa minLen/maxLength, regex và options nếu có |
| Loại khác | Bị loại khỏi proposal |

`email` và `tel` không có validator định dạng riêng nếu schema không cung cấp pattern. Kiểm tra độ dài/options/pattern nằm ở nhánh trường văn bản, không áp dụng tương tự cho nhánh date. Prompt yêu cầu bỏ dữ liệu phủ định, giả định hoặc không chắc chắn, nhưng grounding không có bộ kiểm tra ngữ nghĩa độc lập cho những trường hợp đó.

### 4.2. Node `compose`

**Đầu vào:** chat, session, fields, proposals. **Đầu ra cập nhật state:** output và focus. Node này chạy bằng quy tắc Python, không gọi LLM.

Nếu có proposal và catalogue cho phép `field_proposal`, node tạo block đề xuất, câu hỏi xác nhận và action `fill_fields` yêu cầu xác nhận. Focus của lượt này là danh sách rỗng.

Nếu không vào nhánh đề xuất, node xử lý kết quả ứng dụng nếu có, sau đó lấy tối đa ba key hợp lệ từ `context.missingRequired` để hỏi tiếp. Không có key thiếu thì mời xem lại hoặc cập nhật phiếu. Nếu catalogue không hỗ trợ `field_proposal`, proposal không được phát thành action; node tiếp tục nhánh hỏi trường thiếu.

Hàm `say()` chọn loại block mong muốn nếu được phép, nếu không thì thử `text`. Không có cả lựa chọn tương thích trả 422 `unsupported_output_catalogue`.

### 4.3. Bảng edge của graph

| Edge | Điều kiện | Ý nghĩa |
|---|---|---|
| START → extract | Không có input.event | Tin nhắn cần được trích xuất trước khi phản hồi |
| START → compose | Có input.event | Kết quả ứng dụng không cần trích xuất văn bản |
| extract → compose | Vô điều kiện sau khi extract thành công | Soạn phản hồi từ đề xuất đã kiểm tra |
| compose → END | Vô điều kiện sau khi compose thành công | Kết thúc một lượt xử lý |

Graph không có edge lặp nội bộ. Vòng hỏi → trả lời → đề xuất → xác nhận → hỏi tiếp được tạo bởi nhiều request API. Nếu node ném exception, request dừng theo lỗi; không có error node hoặc retry edge trong graph hiện tại.

## 5. Edge logic của hội thoại đa quy trình

```mermaid
flowchart TD
    TURN[Lượt chat] --> E{Có event?}
    E -->|Có| MATCH[Đối chiếu pending và result]
    MATCH --> RESULT[Xử lý kết quả open / fill / summary]
    E -->|Không| CONTEXT[Kiểm tra context nếu có active]
    CONTEXT --> D[LLM decide]
    D --> I{intent và điều kiện}
    I -->|answer / clarify có reply| SAY[Trả lời; lưu discussion]
    I -->|open với ID hợp lệ| SAME{Đã active đúng quy trình?}
    SAME -->|Có| ASK[Hỏi trường còn thiếu]
    SAME -->|Không| OPEN[Action open_workflow]
    I -->|fill có active| GRAPH[Graph extract → compose]
    I -->|summary có active| SUMMARY[Action show_summary]
    I -->|summary chưa có active| NOFORM[Mời mở phiếu]
    I -->|Còn lại| CHOOSE[Mời chọn quy trình]
    RESULT --> OUTPUT[Output và lưu phiên]
    SAY --> OUTPUT
    ASK --> OUTPUT
    OPEN --> OUTPUT
    GRAPH --> OUTPUT
    SUMMARY --> OUTPUT
    NOFORM --> OUTPUT
    CHOOSE --> OUTPUT
```

Điểm quyết định của các edge là trạng thái thực tế: `fill` chỉ được trích xuất khi đã có active; `open` phải dùng ID thuộc catalogue; `summary` chỉ phát action khi có phiếu. Một yêu cầu mơ hồ nên được model phân loại clarify; hiện code không có confidence score hoặc ngưỡng riêng để kiểm tra mức chắc chắn của quyết định.

## 6. Ví dụ xuyên suốt: mở và điền phiếu

```mermaid
sequenceDiagram
    actor U as Người dùng
    participant G as Widget/Gateway
    participant C as Core
    participant L as LLM
    participant B as Backend
    U->>G: Tôi muốn kê khai hồ sơ Đảng viên
    G->>C: userMessage + context
    C->>L: decide với danh mục phiên
    L-->>C: open + workflowId
    C-->>G: action open_workflow + actionId
    G->>B: Kiểm tra quyền và mở phiếu
    B-->>G: draftId, form, context
    G->>C: action_result khớp ID + context mới
    C-->>G: Hỏi tối đa 3 trường thiếu
    U->>G: Tôi tên Nguyễn Văn An
    G->>C: userMessage + context phiếu
    C->>L: decide
    L-->>C: fill
    C->>L: extract với schema và focus
    L-->>C: Candidate có evidence
    C->>C: Grounding → compose
    C-->>G: field_proposal + fill_fields cần xác nhận
    G-->>U: Hiển thị đề xuất và xác nhận
    U->>G: Đồng ý
    G->>B: Áp dụng giá trị đã xác nhận
    B-->>G: Kết quả và context cập nhật
    G->>C: action_result của fill_fields
    C-->>G: Thông báo kết quả, hỏi tiếp
```

Nút xác nhận thuộc lớp tích hợp. Luồng hiện tại không định nghĩa một intent riêng để Core hiểu câu “Đồng ý” như việc thực thi pending action. Gateway/Widget phải xử lý xác nhận rồi trả `action_result` theo giao thức đã thỏa thuận. Tương tự, khi người dùng muốn xem lại, backend đọc dữ liệu đã lưu và lớp hiển thị dựng bảng; Core không tự dựng bảng tổng hợp từ proposal.

## 7. Lỗi, chi phí và giới hạn cần tính đến

| Tình huống | Hành vi hiện tại |
|---|---|
| Tin nhắn ở chế độ một form | Một lần gọi model để extract |
| Hội thoại answer/open/summary/clarify | Một lần gọi model để decide |
| Hội thoại fill với active | Hai lần gọi model: decide và extract; cộng usage |
| action_result | Không gọi LLM, usage bằng 0 |
| Thiếu khóa LLM | 503 `llm_not_configured` |
| Timeout | 504 `llm_timeout` |
| Provider trả 429 hoặc 503 | 503 `llm_provider_error` |
| Lỗi HTTP khác từ provider | 502 `llm_provider_error` |
| JSON hoặc cấu trúc phản hồi sai | 502 `llm_invalid_response` |

Không có retry LLM tự động hay streaming trong code đang mô tả. Các quy tắc trong prompt giúp giới hạn model, còn schema, grounding, kiểm tra ID và xác nhận backend là các lớp kiểm soát bằng code. Chế độ form trực tiếp không có cơ chế đối chiếu pending/actionId như chế độ hội thoại.

## 8. Hướng mở rộng graph toàn hội thoại

Nếu cần quan sát và kiểm thử từng bước bằng LangGraph, có thể chuyển các bước trong `converse` thành node: `route_event`, `validate_context`, `decide_intent`, `handle_open`, `handle_summary`, `handle_result`, `extract`, `compose`, rồi dùng conditional edges theo event/intent. Đây là đề xuất tái cấu trúc, chưa phải graph đã triển khai.

Nên giữ các phép kiểm tra định danh và nghiệp vụ là code xác định; chỉ dùng LLM ở decide/extract. Vòng chờ người dùng và backend vẫn nên được mô hình hóa rõ qua request và trạng thái pending. Nếu bổ sung checkpoint hoặc interrupt, cần thiết kế cách liên kết thread/session, version và actionId trước khi thay cơ chế lưu hiện tại.

## 9. Mã nguồn tham chiếu

- [workflow.py](../govbot/workflow.py): State, grounding, hai node và graph edges.
- [conversation.py](../govbot/conversation.py): intent routing, active/pending và action_result.
- [provider.py](../govbot/provider.py): prompt, gọi model và parse kết quả.
- [contracts.py](../govbot/contracts.py): hợp đồng request, schema trường và đầu ra model.
- [app.py](../govbot/app.py): API, SQLite, output validation và optimistic concurrency.
- [end2end_chatbot.md](end2end_chatbot.md): mục tiêu và tiêu chí nghiệm thu đa quy trình.
- [fix_workflow.md](fix_workflow.md): định hướng nối backend, Gateway và Widget.
