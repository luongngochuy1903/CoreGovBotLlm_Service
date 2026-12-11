# Knowledge base cho CoreGovBot

**Đề xuất.** Xây kho tri thức theo hai lớp. Bắt đầu bằng **danh mục quy trình có cấu trúc và FAQ đã duyệt**, do backend ứng dụng quản lý. Nối danh mục qua Gateway vào Core và thử trọn luồng với **Kê khai hồ sơ Đảng viên**. Khi có đủ tài liệu dài hoặc câu hỏi nằm ngoài FAQ, bổ sung RAG trên các nguồn đã duyệt. Dùng kết quả thử nghiệm để quyết định có cần tìm kiếm ngữ nghĩa hay không.

## 1. Knowledge base là gì và giúp gì cho LLM?

Knowledge base (KB), hay kho tri thức, là tập thông tin được tổ chức để hệ thống có thể tra cứu và cập nhật. Một KB có thể gồm bản ghi trong database, FAQ, hướng dẫn và tài liệu nghiệp vụ. Mỗi mục nên có nguồn, phạm vi áp dụng và người chịu trách nhiệm cập nhật. LLM sử dụng phần tri thức được cung cấp ở thời điểm trả lời mà không cần huấn luyện lại mỗi lần nội dung thay đổi.

Một KB giúp LLM:

- **Bám vào thông tin của tổ chức.** Khi có bằng chứng phù hợp, model có thể trả lời từ nội dung đã duyệt, giảm nguy cơ tự suy diễn.
- **Theo kịp thay đổi.** Cập nhật nguồn và chỉ mục để các lượt tra cứu sau dùng phiên bản có hiệu lực.
- **Giải thích căn cứ.** Kèm tên tài liệu, mục hoặc đường dẫn để người dùng tự kiểm tra. Khi thiếu nguồn, bot có thể hỏi thêm hoặc nói rõ phần chưa xác định được.
- **Giữ ngữ cảnh gọn.** Khi kho lớn, chỉ gửi các bản ghi hoặc đoạn liên quan. Việc này giới hạn dung lượng prompt, đổi lại hệ thống cần thêm bước truy xuất và đánh giá chất lượng tìm kiếm.

RAG (retrieval-augmented generation) là cách nối KB vào LLM. Ứng dụng tìm thông tin theo câu hỏi, gửi kết quả phù hợp vào ngữ cảnh rồi yêu cầu model trả lời dựa trên kết quả đó. RAG có thể chạy trên SQL, tìm kiếm từ khóa hoặc tìm kiếm vector. Chất lượng câu trả lời phụ thuộc vào nguồn và kết quả truy xuất.

## 2. KB giúp gì cho CoreGovBot hiện tại?

Core đã nhận `conversation.workflows` với `id`, `name`, `aliases` và `description`. Ở phiên hội thoại đa quy trình, Core đưa danh mục của phiên vào lời gọi model để phân biệt hỏi hướng dẫn, yêu cầu mở phiếu, điền phiếu và xem lại. Core kiểm tra ID trước khi phát `open_workflow`, rồi chỉ cập nhật phiếu đang hoạt động khi nhận `action_result` thành công và khớp thao tác chờ. Tích hợp HTTP hiện tại của Gateway gửi `formSchemaSummary` cho luồng một biểu mẫu. Vì vậy, việc đầu tiên là nối danh mục đa quy trình từ backend qua Gateway vào Core. [Hợp đồng Core](../govbot/contracts.py) · [Điều phối hội thoại](../govbot/conversation.py) · [Gateway HTTP](../../DropInGovBot_Service/src/govbot/gateway/llm_http.py) · [Kế hoạch tích hợp](fix_workflow.md)

| Người dùng hỏi hoặc yêu cầu | Dữ liệu dùng và hành vi mong muốn |
| --- | --- |
| “Tôi có thể làm những quy trình nào?” | Dùng danh mục đã lọc theo tenant và quyền để liệt kê các quy trình khả dụng. |
| “Kê khai hồ sơ Đảng viên dùng để làm gì?” | Dùng mô tả quy trình hoặc FAQ đã duyệt để giải thích. |
| “Mở phiếu kê khai hồ sơ Đảng viên giúp tôi.” | Dùng danh mục để xác định ID. Backend kiểm tra quyền và trạng thái quy trình trước khi mở phiếu. |
| “Trường này cần nhập theo định dạng nào?” | Dùng schema của phiếu đang mở để xác định trường và ràng buộc. Nếu cần giải thích nghiệp vụ, tra hướng dẫn theo quy trình và trường. |
| “Tôi cần chuẩn bị giấy tờ gì?” | Tra FAQ hoặc tài liệu còn hiệu lực. Nếu chưa có căn cứ cho câu hỏi, nói rõ và xin thêm thông tin nếu cần. |
| “Cho tôi xem lại phiếu vừa điền.” | Dùng dữ liệu phiếu hiện tại từ backend qua luồng xem lại. Hồ sơ cá nhân và giá trị đang nhập thuộc dữ liệu nghiệp vụ, nằm ngoài kho tri thức dùng chung. |

Schema backend và kiểm tra nghiệp vụ tiếp tục quyết định trường nào hợp lệ. Khi bot đề xuất điền phiếu, Core kiểm tra bằng chứng trích từ lời người dùng và yêu cầu xác nhận trước khi điền. Tài liệu hướng dẫn chỉ phục vụ giải thích. [Luồng trích xuất và xác nhận](../govbot/workflow.py)

## 3. Các hướng xây dựng

| Hướng | Phù hợp khi | Chi phí và giới hạn |
| --- | --- | --- |
| Đưa danh mục nhỏ vào prompt | Số quy trình ít và danh mục đã được lọc theo quyền. Đây là cách Core đang dùng cho phiên đa quy trình. | Dễ tích hợp. Số token và độ khó phân biệt quy trình tăng khi danh mục lớn. |
| KB có cấu trúc, tra cứu bằng ID và từ khóa | Có danh mục, bí danh, FAQ và quy tắc nghiệp vụ rõ ràng. | Dễ sửa, gắn quyền và kiểm thử. Cần bổ sung bí danh hoặc từ khóa cho cách diễn đạt phổ biến. |
| RAG bằng tìm kiếm toàn văn | Có nhiều tài liệu dài, câu hỏi chứa tên biểu mẫu, mã hoặc thuật ngữ cụ thể. | Cần chuẩn hóa tiếng Việt, chia tài liệu theo mục và quản lý phiên bản chỉ mục. Có thể bỏ sót câu hỏi diễn đạt khác tài liệu. |
| RAG ngữ nghĩa hoặc kết hợp từ khóa và vector | Dữ liệu đánh giá cho thấy tìm kiếm từ khóa thường bỏ sót câu hỏi đồng nghĩa. Tìm kiếm kết hợp hữu ích khi cả mã chính xác và ngữ nghĩa đều quan trọng. | Thêm chi phí embedding, lập chỉ mục và tinh chỉnh xếp hạng. Vẫn cần lọc quyền và phiên bản trước khi cung cấp đoạn trích cho model. |
| Đồ thị tri thức | Câu trả lời thường xuyên phải nối nhiều quan hệ như thủ tục, đối tượng, đơn vị phụ trách và văn bản thay thế. | Cần mô hình hóa và duy trì các quan hệ. Danh mục và FAQ hiện tại có thể biểu diễn bằng các bảng liên kết theo ID. |

Fine-tuning phục vụ mục tiêu khác, chẳng hạn cải thiện định dạng đầu ra hoặc cách phân loại yêu cầu. Dữ liệu nghiệp vụ cần cập nhật và dẫn nguồn nên nằm trong KB và được cung cấp khi trả lời.

## 4. Thiết kế phù hợp cho GovBot

### Lớp 1. Danh mục và FAQ có cấu trúc

Dùng database nghiệp vụ hiện có làm nguồn chính. Backend quản lý danh mục theo tenant, lọc theo người dùng và cấp schema khi mở phiếu. Gateway lấy danh mục ở `POST /v1/session` rồi gửi `conversation.workflows` đến Core. Giữ luồng một biểu mẫu cho các tích hợp đang dùng `formSchemaSummary`. Các phiên mới nhận danh mục cập nhật. Backend vẫn kiểm tra quyền và trạng thái khi thực thi để xử lý trường hợp danh mục trong phiên đã cũ.

| Dữ liệu | Trường đề xuất |
| --- | --- |
| Danh mục quy trình | `tenantId`, `workflowId` ổn định, mã nghiệp vụ, tên, bí danh, mô tả ngắn, trạng thái. |
| FAQ | ID, tenant hoặc phạm vi dùng chung do backend kiểm soát, `workflowId` và `fieldKey` khi áp dụng, câu hỏi, cách diễn đạt khác, câu trả lời, nguồn, phiên bản, trạng thái duyệt và thời gian hiệu lực. |

Với danh mục nhỏ, tiếp tục truyền toàn bộ danh mục **đã lọc quyền** vào ngữ cảnh của Core. Với FAQ, ưu tiên tra theo quy trình đang mở hoặc quy trình được nhắc đến, rồi so khớp câu hỏi và bí danh. Xếp tên hoặc mã khớp chính xác lên trước. Có thể chuẩn hóa hoa thường và bổ sung so khớp không dấu, đồng thời hỏi lại khi nhiều quy trình cùng khớp. Chỉ gửi FAQ phù hợp vào nhánh trả lời hướng dẫn. Bước này cần bổ sung đường lấy FAQ và ngữ cảnh trả lời cho Core.

### Lớp 2. Truy xuất tài liệu có dẫn nguồn

Khi FAQ thường xuyên thiếu câu trả lời hoặc khó duy trì vì hướng dẫn dài, chọn một nhóm tài liệu đã duyệt để thử RAG. Tách theo đề mục, giữ tiêu đề, đường dẫn hoặc trang/mục, tenant, phạm vi quyền, quy trình, phiên bản và ngày hiệu lực cho từng đoạn. Lọc quyền và hiệu lực trước khi chọn đoạn liên quan. Khi tài liệu bị thay thế, bỏ phiên bản cũ khỏi tập truy xuất đang hoạt động.

Bắt đầu bằng tìm kiếm toàn văn và đo xem các câu hỏi thực tế có tìm được đúng đoạn hay không. Thêm vector nếu lỗi chủ yếu đến từ các câu diễn đạt khác từ khóa. Core có thể trả lời kèm tên nguồn và mục trong block văn bản hiện tại. Nếu cần hiển thị trích dẫn thành phần tử riêng, mở rộng hợp đồng đầu ra và Widget sau khi thống nhất định dạng.

Ở cả hai lớp, Core chỉ gửi model phần tri thức cần cho câu hỏi. Nội dung truy xuất là dữ liệu để tham khảo. Tạo phiếu, điền và xem lại vẫn đi qua hợp đồng action, kiểm tra quyền, xác nhận và kết quả từ backend tương ứng.

## 5. Thứ tự triển khai và cách kiểm chứng

1. **Nối danh mục cho một quy trình.** Đăng ký Kê khai hồ sơ Đảng viên, nối Backend → Gateway → Core, rồi kiểm chứng từ câu hỏi liệt kê quy trình đến thao tác mở và câu hỏi về trường bắt buộc đầu tiên. Dùng thêm một tài khoản thiếu quyền để kiểm tra danh mục trả về và quyền mở phiếu.
2. **Thêm FAQ thực tế.** Chọn các câu hỏi phổ biến đã có nguồn được duyệt. Kiểm tra câu tiếng Việt có dấu, không dấu, nhiều cách gọi, câu hỏi mơ hồ, câu thiếu căn cứ và FAQ đã hết hiệu lực. Kiểm tra “Quy trình này là gì?” chỉ tạo câu trả lời, còn “Mở quy trình này” đi qua luồng action.
3. **Đo trước khi mở rộng.** Ghi nhận tỷ lệ tìm đúng quy trình hoặc nguồn, tỷ lệ câu trả lời có căn cứ, tỷ lệ hỏi lại hợp lý, độ trễ và token. Đưa ca rò quyền giữa tenant, trả lời từ nguồn hết hiệu lực và mở nhầm phiếu vào bộ kiểm thử hồi quy. Dùng các câu hỏi chưa trả lời được để quyết định nên bổ sung FAQ, sửa cách tra cứu hay đưa tài liệu dài vào RAG.
