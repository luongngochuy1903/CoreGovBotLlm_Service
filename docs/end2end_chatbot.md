# Core Gov Bot hội thoại đa quy trình

## Mục tiêu v1

Người dùng có thể hỏi bot làm được gì, xem các quy trình được hỗ trợ, chọn một quy trình bằng tiếng Việt tự nhiên, điền phiếu nháp qua hội thoại và xem lại dữ liệu đã lưu. Bàn giao Core, demo chạy xuyên luồng với backend giả lập và tài liệu tích hợp cho đội gateway. Luồng v1 kết thúc ở bước xem lại phiếu nháp.

## Luồng hội thoại

- Giới thiệu và hướng dẫn. Backend cấp mô tả năng lực của bot và danh mục quy trình được phép dùng trong phiên. Mỗi mục có ID, tên, tên gọi khác và mô tả ngắn. Core dùng danh mục này để trả lời các câu như “Bot làm được gì?”, “Có những quy trình nào?” và câu hỏi sơ bộ về từng quy trình. Khi danh mục thiếu thông tin để trả lời, bot nói rõ phần còn thiếu.
- Chọn quy trình và mở phiếu. LLM nhận diện ý định và chọn ID trong danh mục. Nếu có nhiều lựa chọn phù hợp, bot hỏi lại bằng tên các quy trình. Nếu người dùng chỉ hỏi về quy trình, bot trả lời ngay trong chat. Khi người dùng yêu cầu bắt đầu một quy trình xác định, Core phát hành động open_workflow. Backend kiểm tra quyền, mở phiếu và trả về ID quy trình, ID phiếu, schema Form và context chính thức. Core bắt đầu hỏi các trường còn thiếu sau khi backend báo mở thành công. Nếu đang có phiếu khác, bot hỏi xác nhận trước khi chuyển.
- Thu thập thông tin. Tái sử dụng extractor và kiểm tra giá trị hiện có. Core đề xuất giá trị từ tin nhắn, người dùng xác nhận, rồi backend mới ghi qua fill_fields. Sau khi backend trả kết quả cùng context mới, bot báo kết quả và hỏi tối đa ba trường bắt buộc còn thiếu. Trong khi điền, người dùng vẫn có thể hỏi về bot hoặc quy trình và tiếp tục điền bằng câu trả lời ngắn.
- Xem lại phiếu. Khi người dùng hỏi “Tổng hợp lại thông tin đã điền”, Core phát show_summary cho phiếu đang mở. Backend đọc dữ liệu chính thức và trả bảng nhãn–giá trị cho lớp hiển thị. Giá trị đang chờ xác nhận chỉ xuất hiện sau khi lưu thành công. Nếu chưa mở phiếu, bot giải thích và mời chọn quy trình.

## Hợp đồng Core và backend

- Mở rộng /api/v1/init với cấu hình hội thoại tùy chọn gồm mô tả bot và danh mục quy trình. Phiên có danh mục có thể bắt đầu trước khi có schema form. Caller gửi formSchemaSummary theo hợp đồng hiện tại tiếp tục dùng luồng điền một form.
- Giữ /api/v1/chat và cơ chế kiểm tra requiredOutputSchema. Phiên đa quy trình bổ sung các action open_workflow và show_summary vào catalogue và schema đầu ra. Action mở phiếu mang ID quy trình. Action xem lại và action điền mang ID quy trình và ID phiếu. Mở rộng action_result để gắn kết quả với hành động và phiếu tương ứng. Core chỉ cập nhật phiếu đang hoạt động sau kết quả mở thành công và bỏ qua việc áp dụng kết quả không khớp phiếu hoặc thao tác chờ.
- Thêm bước nhận diện ý định trước extractor, với các nhánh hỏi đáp, chọn quy trình, cung cấp dữ liệu, xem lại và hỏi làm rõ. Core kiểm tra ID do model đề xuất với danh mục phiên. Backend giữ quyền truy cập và dữ liệu phiếu. Core lưu danh mục, tham chiếu phiếu đang mở, thao tác đang chờ và các trường vừa hỏi để hiểu lượt kế tiếp. Bảng tổng hợp được dựng từ dữ liệu backend, bên ngoài LLM.
- Dùng demo backend giả lập với Kê khai hồ sơ Đảng viên và một quy trình thử nghiệm có schema khác. Demo đi qua API Core, thực thi các action, gửi kết quả về Core và hiển thị bảng để đội backend có luồng tham chiếu cho gateway thật.

## Kiểm thử và nghiệm thu

- Chạy xuyên luồng từ “Bot làm được gì?” → “Có những quy trình nào?” → “Tôi muốn kê khai Đảng viên” → mở đúng phiếu → trả lời câu hỏi của bot → xác nhận lưu → xem bảng chứa giá trị vừa lưu.
- Kiểm tra hai quy trình mở đúng hai schema. Yêu cầu mơ hồ dẫn đến câu hỏi làm rõ, còn câu hỏi tìm hiểu quy trình không mở phiếu. Chuyển phiếu cần xác nhận và kết quả đến muộn từ phiếu cũ không cập nhật phiếu hiện tại.
- Kiểm tra câu hỏi xen giữa lúc điền, xem lại khi chưa có phiếu, bảng bỏ qua giá trị chưa lưu, lỗi mở hoặc ghi phiếu, và ID quy trình lạ do model trả về.
- Chạy lại test của luồng một form và kiểm tra schema đầu ra cho cả caller hiện tại lẫn caller đa quy trình