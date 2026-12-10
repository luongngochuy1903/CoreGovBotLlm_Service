# Báo cáo thay đổi Core Gov Bot đa quy trình

## Thay đổi đã triển khai

Core Gov Bot bổ sung chế độ hội thoại đa quy trình. LLM nhận diện ý định trước khi gọi extractor, giúp bot trả lời câu hỏi về năng lực và quy trình, hỏi làm rõ lựa chọn, mở phiếu, thu thập dữ liệu hoặc yêu cầu xem lại phiếu.

- `POST /api/v1/init` nhận mô tả bot và danh mục quy trình do backend cấp qua `conversation`. Phiên đa quy trình có thể bắt đầu khi chưa có form. Caller dùng `formSchemaSummary` tiếp tục sử dụng luồng một form.
- Khi người dùng chọn quy trình, Core gửi `open_workflow`. Backend mở phiếu và trả schema tương ứng. Core hỏi tối đa ba trường bắt buộc còn thiếu. Chuyển sang quy trình khác cần xác nhận.
- Core tái sử dụng extractor và các kiểm tra giá trị hiện có. `fill_fields` yêu cầu xác nhận trước khi backend ghi phiếu. `show_summary` yêu cầu backend hiển thị bảng từ dữ liệu đã lưu.
- Core lưu tham chiếu phiếu hiện tại, thao tác đang chờ và các trường vừa hỏi theo phiên. Backend gửi `action_result` kèm `actionId` và các định danh liên quan. Core trả HTTP 409 khi kết quả không khớp thao tác đang chờ hoặc context không khớp phiếu.
- Demo terminal gọi Core và LLM đã cấu hình, dùng backend trong bộ nhớ để mô phỏng hai quy trình. Xem [hợp đồng backend](backend-setup.md#hội-thoại-đa-quy-trình) và [mã demo](../scripts/conversation_demo.py).

## Chạy test tay

Từ thư mục `CoreGovBotLlm_Service`, cấu hình `GOVBOT_SERVICE_KEY` và `GOVBOT_LLM_API_KEY` hoặc `OPENROUTER_API_KEY` trong `.env`.

Mở terminal thứ nhất để chạy Core.

```bash
.venv/bin/python -m uvicorn govbot.app:app --host 127.0.0.1 --port 8010
```

Mở terminal thứ hai trong cùng thư mục để chạy demo.

```bash
.venv/bin/python -m scripts.conversation_demo
```

Nhập từng câu theo thứ tự. Khi demo hỏi xác nhận, nhập `y` để đồng ý hoặc `n` để hủy. Enter ở dòng trống sẽ thoát và lần chạy tiếp theo tạo phiên demo mới.

| Bước | Nhập | Kết quả mong đợi |
|---|---|---|
| 1 | Bot làm được gì? | Bot giới thiệu khả năng hướng dẫn quy trình, điền và xem lại phiếu. |
| 2 | Có những quy trình nào? | Bot nêu Kê khai hồ sơ Đảng viên và Đăng ký sinh hoạt thử nghiệm. |
| 3 | Quy trình kê khai hồ sơ Đảng viên dùng để làm gì? | Bot giải thích mục đích của quy trình. |
| 4 | Cho tôi xem lại phiếu. | Bot báo chưa mở phiếu và hỏi người dùng muốn chọn quy trình nào. |
| 5 | Tôi muốn kê khai hồ sơ Đảng viên. | Demo mở phiếu và bot hỏi họ tên, ngày sinh. |
| 6 | Tôi tên Nguyễn Minh An. Sau đó nhập `y`. | Bot đề xuất họ tên, chờ xác nhận rồi hỏi ngày sinh còn thiếu. |
| 7 | Quy trình này dùng để làm gì? | Bot trả lời câu hỏi xen ngang trong khi phiếu đang mở. |
| 8 | Tôi sinh ngày 12/03/1985. Sau đó nhập `n`. | Demo hủy lần ghi ngày sinh. |
| 9 | Tổng hợp thông tin tôi đã điền. | Terminal in bảng có họ tên Nguyễn Minh An. Ngày sinh đã hủy nằm ngoài bảng. |
| 10 | Tôi muốn chuyển sang đăng ký sinh hoạt thử nghiệm. Sau đó nhập `n`. | Bot hỏi xác nhận chuyển. Hỏi xem lại và kiểm tra họ tên vẫn thuộc phiếu hiện tại. |
| 11 | Yêu cầu chuyển quy trình lần nữa và nhập `y`. | Demo mở phiếu sinh hoạt và bot hỏi **Chủ đề**. |

## Kết quả kiểm thử

Lần chạy kiểm thử khi triển khai đạt **4/4 test**, gồm luồng một form và luồng đa quy trình với LLM giả lập. Bộ test kiểm tra mở phiếu, xác nhận hoặc hủy ghi, tổng hợp, chuyển quy trình và từ chối kết quả đến muộn. Bảng trên là kịch bản xác minh hành vi với model thật qua demo backend. Tích hợp gateway thật chưa được xác minh.
