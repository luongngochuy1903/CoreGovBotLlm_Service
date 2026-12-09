# Kế hoạch xây dựng Core GovBot LLM Service

Ngày lập: 08/12/2026.

Trạng thái: kế hoạch đề xuất, chưa triển khai.

## 1. Mục tiêu và phạm vi

Xây dựng chatbot/agent hỗ trợ người dùng hoàn thành thủ tục trên web bằng hội thoại và tài liệu cá nhân. Người dùng nêu yêu cầu, cung cấp thông tin bằng text hoặc ảnh giấy tờ; GovBot xác định thông tin cần thiết, trích xuất, hỏi bổ sung, điền biểu mẫu và hỗ trợ kiểm tra trước khi gửi.

Quy trình đầu tiên: **kê khai/cập nhật hồ sơ Đảng viên** trên ứng dụng `MockAppForGovBot_Service`. Sau khi hoàn thiện quy trình này, mở rộng sang các thủ tục khác qua danh mục workflow.

Nguyên tắc: **AI hiểu ngôn ngữ và đề xuất thao tác; backend quyết định tính hợp lệ, quyền thực hiện và việc lưu/nộp hồ sơ.**

## 2. Nền tảng hiện có

Ứng dụng chủ dùng FastAPI, SQLite và JavaScript thuần. Các đường dẫn bên dưới tương đối từ thư mục `docs/` này.

| Thành phần | Vai trò có thể tái sử dụng |
|---|---|
| [form_schema.py](../../MockAppForGovBot_Service/backend/form_schema.py) | Định nghĩa chung cho 10 bước, trường bắt buộc, lựa chọn hợp lệ, điều kiện phụ thuộc và quy tắc chéo |
| [validation.py](../../MockAppForGovBot_Service/backend/validation.py) | Kiểm tra định dạng, tính đầy đủ và nhất quán của dữ liệu |
| [routes.py](../../MockAppForGovBot_Service/backend/routes.py) | Tạo phiếu, lưu nháp, quản lý bản ghi, kiểm tra và gửi phê duyệt |
| [main.js](../../MockAppForGovBot_Service/web/js/main.js) | `window.formBridge` để đọc giá trị, điền trường đơn và chuyển bước |

Schema và validator của ứng dụng chủ là nguồn quy tắc chính thức. Không sao chép toàn bộ quy tắc sang prompt để AI tự diễn giải lại.

Các khoảng trống cần xử lý:

- API lưu nháp hiện vẫn lưu giá trị sai định dạng rồi trả lỗi. Dữ liệu AI đề xuất cần được kiểm tra trước khi áp dụng.
- `formBridge` chưa hỗ trợ thao tác với danh sách như quá trình công tác, đào tạo và quan hệ gia đình.
- API thêm bản ghi danh sách yêu cầu dữ liệu hợp lệ ngay; chatbot cần vùng lưu tạm cho bản ghi đang thu thập qua nhiều lượt.
- Chưa có phiên hội thoại, OCR, nguồn gốc dữ liệu, kiểm soát xung đột sửa tay và cơ chế chống ghi trùng khi retry.

## 3. Trải nghiệm mục tiêu

```mermaid
flowchart TD
    A[Người dùng nêu yêu cầu] --> B[Xác định quy trình và mở phiếu nháp]
    B --> C[Đọc hồ sơ hiện có và xác định thông tin thiếu]
    C --> D[Hỏi theo nhóm nhỏ]
    D --> E[Nhận text hoặc ảnh giấy tờ]
    E --> F[Trích xuất, chuẩn hóa và đối chiếu]
    F --> G{Có lỗi hoặc mâu thuẫn?}
    G -->|Có| D
    G -->|Không| H[Cập nhật nháp và hiển thị thay đổi]
    H --> I{Đã đủ thông tin cần thiết?}
    I -->|Chưa| D
    I -->|Rồi| J[Người dùng xem lại và xác nhận gửi]
    J --> K[Backend kiểm tra lại và gửi phê duyệt]
```

Ví dụ hội thoại:

> **Người dùng:** Tôi muốn kê khai thông tin Đảng viên.
>
> **GovBot:** Tôi sẽ hỗ trợ đồng chí hoàn thiện hồ sơ. Đồng chí có thể gửi ảnh CCCD để điền thông tin cá nhân hoặc nhập trực tiếp.
>
> **Người dùng:** Gửi ảnh CCCD.
>
> **GovBot:** Tôi đọc được họ tên, ngày sinh và số CCCD. Đồng chí kiểm tra các thông tin này trước khi áp dụng. Hồ sơ còn thiếu số điện thoại, chi bộ và ngày vào Đảng.

Yêu cầu hội thoại:

- Hỏi khoảng 2–4 thông tin liên quan mỗi lượt, điều chỉnh theo câu trả lời.
- Cho phép cung cấp nhiều trường trong một câu, trả lời ngoài thứ tự và sửa thông tin cũ.
- Tận dụng dữ liệu đã có, tập trung vào phần thiếu và phần cần cập nhật.
- Phân biệt chưa cung cấp, không có và không áp dụng.
- Hiển thị thay đổi, nguồn dữ liệu và lỗi tại trường tương ứng; cho phép sửa hoặc hoàn tác.
- Lưu tiến độ để người dùng có thể quay lại tiếp tục.

## 4. Kiến trúc core AI

`CoreGovBotLlm_Service` phụ trách hội thoại, điều phối và trích xuất. Ứng dụng chủ tiếp tục sở hữu hồ sơ, schema, validation nghiệp vụ, quyền truy cập và chuyển trạng thái phê duyệt. Hai bên tích hợp qua contract API có phiên bản; không để core AI ghi trực tiếp database của ứng dụng chủ.

| Module | Trách nhiệm |
|---|---|
| Workflow Registry | Danh mục quy trình, phiên bản schema và các thao tác được phép |
| Conversation Orchestrator | Quản lý phiên, thông tin thiếu, lỗi, mâu thuẫn và bước tiếp theo |
| LLM Adapter | Hiểu yêu cầu, trích xuất từ hội thoại và diễn đạt câu hỏi; cho phép thay nhà cung cấp |
| Document Extraction | Kiểm tra ảnh, OCR, nhận diện loại giấy tờ và trích xuất trường |
| Validation & Mapping | Chuẩn hóa, ánh xạ lựa chọn và gọi validator của ứng dụng chủ |
| Host App Connector / Action Service | Đọc phiếu và áp dụng thay đổi qua nghiệp vụ của ứng dụng chủ |

Bản đầu dùng một agent với công cụ giới hạn và luồng trạng thái rõ ràng. Chưa cần nhiều agent hoặc vector database. Chỉ bổ sung truy xuất tài liệu khi có nhu cầu tra cứu hướng dẫn ngoài schema.

Danh sách công cụ dự kiến:

```text
get_workflow_schema
get_current_draft
get_missing_fields
extract_document
propose_changes
validate_changes
apply_changes
validate_draft
```

Backend kiểm tra tham số và quyền của mọi thao tác. Danh tính người dùng và phạm vi phiếu phải được xác định từ phiên đăng nhập hoặc ngữ cảnh xác thực đã được ứng dụng chủ xác minh, không lấy theo lựa chọn tự do của model.

Đầu ra trích xuất sử dụng JSON Schema/Pydantic. Với nhà cung cấp hỗ trợ, dùng structured outputs/function calling. Đúng cấu trúc không đồng nghĩa đúng dữ liệu; vẫn phải kiểm tra bằng validator nghiệp vụ.

## 5. Trạng thái và dữ liệu hội thoại

Lưu trạng thái nghiệp vụ riêng, không phụ thuộc việc model nhớ toàn bộ lịch sử chat:

- Người dùng, workflow, phiên bản schema và phiếu đang xử lý.
- Các trường còn thiếu, lỗi và mâu thuẫn chưa giải quyết.
- Giá trị đề xuất nhưng chưa áp dụng.
- Bản ghi danh sách đang thu thập dở.
- Nguồn dữ liệu và trạng thái xác nhận cho từng giá trị.
- Lịch sử thao tác phục vụ giải thích, sửa đổi và hoàn tác.

Ví dụ metadata nội bộ:

```json
{
  "field": "dob",
  "proposed_value": "1990-05-12",
  "source": {
    "type": "document",
    "document_id": "doc_123",
    "page": 1
  },
  "status": "needs_confirmation"
}
```

Với OCR, bổ sung đoạn văn bản/vùng ảnh làm bằng chứng. Không dùng điểm tự đánh giá của LLM làm căn cứ duy nhất để tự động chấp nhận.

Trạng thái hội thoại dự kiến:

```text
collecting → resolving_conflicts → ready_for_review
           → awaiting_confirmation → submitted
```

Cho phép quay về thu thập hoặc xử lý mâu thuẫn nếu phát hiện lỗi hay người dùng sửa thông tin. Trạng thái hội thoại tách biệt với trạng thái phiếu `draft`, `pending`, `approved`, `rejected` của ứng dụng chủ.

## 6. Pipeline OCR và ánh xạ dữ liệu

```text
Ảnh → kiểm tra chất lượng → OCR → trích xuất trường
    → chuẩn hóa → đối chiếu schema và hồ sơ → xác nhận → áp dụng
```

Phạm vi ban đầu:

- CCCD/căn cước: mặt trước, bổ sung mặt sau khi cần.
- Passport: trang thông tin.
- Ảnh mờ, thiếu góc hoặc không đọc được: yêu cầu chụp lại và cho phép nhập tay.

Thử PaddleOCR chạy nội bộ làm baseline vì có hỗ trợ tiếng Việt. Benchmark trên ảnh giấy tờ đại diện trước khi chọn chính thức. Bọc OCR qua adapter để có thể thay engine mà không đổi workflow.

Quy tắc ánh xạ:

- Số passport không được điền vào trường `cccd`.
- Nơi thường trú, quê quán và nơi đăng ký khai sinh là các thông tin khác nhau.
- Không suy đoán dân tộc, tôn giáo hoặc thông tin Đảng từ tên hay ảnh.
- Không tự chuyển địa chỉ trên giấy tờ sang danh mục hành chính khác nếu chưa có ánh xạ chắc chắn.
- Khi giấy tờ và hồ sơ hiện có khác nhau, hiển thị các giá trị cùng nguồn để người dùng chọn.
- Chuẩn hóa ngày tháng, số giấy tờ và lựa chọn theo schema của ứng dụng chủ.
- Giấy tờ chỉ cung cấp một phần dữ liệu; các trường còn thiếu phải hỏi bổ sung.

## 7. Đồng bộ với ứng dụng chủ

Backend ứng dụng chủ áp dụng thay đổi và trả dữ liệu chính thức sau thao tác. Frontend nhận dữ liệu mới để hiển thị; `formBridge` hỗ trợ đánh dấu trường, cập nhật giao diện và chuyển bước. Không để frontend và agent cùng ghi một thay đổi hai lần.

Các phần cần bổ sung:

1. API kiểm tra đề xuất, trả dữ liệu trước/sau và lỗi mà chưa ghi hồ sơ.
2. API áp dụng các thay đổi được chọn, kiểm tra lại quyền, trạng thái và validation.
3. Đồng bộ giao diện qua SSE hoặc tải lại phiếu sau thao tác.
4. Phiên bản phiếu để phát hiện người dùng đang sửa tay khi agent xử lý; xung đột phải được đối chiếu thay vì âm thầm ghi đè.
5. Mã thao tác để retry không tạo trùng bản ghi.
6. Vùng lưu tạm cho các mục danh sách chưa đủ trường bắt buộc.
7. Giới hạn số bước gọi công cụ, thời gian và retry để tránh vòng lặp agent.

Lưu kết quả từng thao tác để có thể tiếp tục nếu một lượt xử lý bị gián đoạn. Việc hoàn tác cần kiểm tra phiên bản hiện tại để không xóa các chỉnh sửa mới hơn của người dùng.

## 8. Verification và xác nhận gửi

| Mức | Nội dung |
|---|---|
| Kiểm tra định dạng | CCCD đúng số chữ số, ngày hợp lệ, giá trị thuộc danh sách |
| Kiểm tra nhất quán | Quy tắc ngày tháng và đối chiếu dữ liệu giữa các nguồn |
| Người dùng xác nhận | Xem lại dữ liệu đã trích xuất và duyệt bản kê khai cuối |

OCR đọc được giấy tờ không đồng nghĩa xác thực giấy tờ hoặc danh tính. Xác minh với nguồn có thẩm quyền, nếu cần, là tích hợp riêng.

Lần gửi cuối yêu cầu người dùng xác nhận rõ ràng, gắn với đúng phiên bản hồ sơ đã xem. Nếu hồ sơ thay đổi sau xác nhận, phải xem lại trước khi gửi. Backend kiểm tra lại toàn bộ rồi mới chuyển phiếu sang chờ phê duyệt.

## 9. Dữ liệu cá nhân và quyền truy cập

- Kiểm tra quyền theo phiên đăng nhập cho phiên chat, tài liệu và mọi thao tác lên phiếu.
- File giấy tờ được lưu riêng tư với quyền truy cập giới hạn.
- Xác định thời hạn lưu/xóa ảnh, kết quả OCR và lịch sử hội thoại.
- Che dữ liệu cá nhân trong log; kiểm soát cả trace/debug của các thành phần AI.
- Chỉ gửi dữ liệu cần thiết sang nhà cung cấp AI; chốt phương án xử lý nội bộ hay dịch vụ ngoài trước pilot với dữ liệu thật.
- Giới hạn loại file, kích thước và tài nguyên xử lý ảnh.
- Nội dung trong ảnh/tài liệu được coi là dữ liệu không đáng tin cậy, không được phép thay đổi chỉ dẫn hoặc quyền của agent.
- Dùng dữ liệu giả hoặc đã được xử lý phù hợp khi phát triển và kiểm thử.

## 10. Lộ trình triển khai

Ước lượng cho một lập trình viên làm chính, dựa trên ứng dụng hiện tại. Điều chỉnh sau khi chọn model, chốt API tích hợp và thử OCR. Đây là thời gian cho bản pilot, chưa phải cam kết triển khai production.

| Giai đoạn | Công việc | Kết quả nghiệm thu | Ước lượng |
|---|---|---|---|
| 1. Chuẩn hóa nghiệp vụ | Định nghĩa workflow, contract API, service dùng chung và kiểm tra trước khi lưu | Web và AI dùng chung quy tắc | 3–5 ngày |
| 2. Chatbot text | Phiên hội thoại, trích xuất, hỏi bổ sung và điền trường đơn | Hoàn thành thông tin cơ bản qua chat | 5–7 ngày |
| 3. Hoàn thiện 10 bước | Danh sách, sửa/xóa mục, lưu tiến độ và tiếp tục phiên | Hoàn thiện toàn bộ hồ sơ bằng text | 4–6 ngày |
| 4. OCR | Upload, đọc CCCD/passport, đối chiếu, xác nhận và xử lý ảnh lỗi | Điền từ ảnh, xử lý mâu thuẫn | 5–8 ngày |
| 5. Hoàn thiện pilot | Đồng bộ sửa tay, xác nhận gửi, đo chất lượng và kiểm thử | Luồng đầu cuối ổn định | 4–6 ngày |

Tổng khoảng **4–7 tuần**. Ưu tiên kiểm chứng luồng nghiệp vụ bằng text trước khi tích hợp OCR.

## 11. Kiểm thử và đánh giá

Các ca nghiệm thu quan trọng:

- Hồ sơ trống, hồ sơ đã có một phần thông tin và hồ sơ đầy đủ cần cập nhật.
- Một câu chứa nhiều trường, trả lời ngoài thứ tự và sửa giá trị đã điền.
- Trường bắt buộc có điều kiện, lựa chọn phụ thuộc và quy tắc chéo.
- Bản ghi công tác/gia đình thu thập qua nhiều lượt; tránh tạo trùng.
- Ảnh mờ, giấy tờ không phù hợp và dữ liệu giữa các nguồn mâu thuẫn.
- Người dùng sửa tay trong lúc agent chạy; phát hiện xung đột phiên bản.
- Timeout/retry không gây ghi trùng hoặc gửi phiếu nhiều lần.
- Mở lại phiên vẫn tiếp tục đúng tiến độ.
- Không đọc/sửa hồ sơ người khác và không gửi khi chưa có xác nhận hợp lệ.
- Nội dung độc hại trong chat/tài liệu không vượt được giới hạn công cụ và phân quyền.

Chỉ số theo dõi:

- Độ chính xác trích xuất theo từng trường, đặc biệt số định danh và ngày sinh.
- Tỷ lệ hoàn thành quy trình và số lượt hỏi bổ sung.
- Tỷ lệ người dùng phải sửa dữ liệu AI/OCR đề xuất.
- Độ trễ từng lượt, chi phí mỗi hồ sơ và tỷ lệ lỗi/retry.
- Lỗi ghi đè, ghi trùng và vi phạm xác nhận/phân quyền.

Chốt bộ dữ liệu đánh giá và ngưỡng nghiệm thu sau giai đoạn baseline; không tuyên bố độ chính xác khi chưa đo.

## 12. Mốc triển khai đầu tiên

**Người dùng đăng nhập → yêu cầu kê khai → trao đổi bằng text → GovBot điền thông tin cơ bản vào phiếu nháp → chỉ ra chính xác phần còn thiếu.**

Mốc này kiểm chứng kết nối giữa core AI và ứng dụng chủ, khả năng trích xuất, validation và đồng bộ biểu mẫu trước khi mở rộng sang danh sách và OCR.

Các quyết định cần chốt trong giai đoạn đầu: nhà cung cấp/model LLM, phần cứng OCR, phương án xác thực giữa hai service, chính sách lưu tài liệu và bộ ảnh đánh giá. Thiết kế adapter cho phép thay lựa chọn kỹ thuật sau khi benchmark.

## 13. Tài liệu tham khảo

- [OpenAI Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs): đầu ra theo schema; vẫn cần validation nghiệp vụ.
- [OpenAI Function Calling](https://developers.openai.com/api/docs/guides/function-calling): kết nối model với công cụ do ứng dụng kiểm soát.
- [PaddleOCR OCR pipeline](https://github.com/PaddlePaddle/PaddleOCR/blob/main/docs/version3.x/pipeline_usage/OCR.en.md): cấu hình OCR và ngôn ngữ hỗ trợ, bao gồm tiếng Việt.
