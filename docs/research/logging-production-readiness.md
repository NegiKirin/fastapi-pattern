# Logging production cho FastAPI nhiều worker

**Phạm vi:** FastAPI/Uvicorn, log ứng dụng và HTTP access log, không khóa vào vendor. Báo cáo dựa trên bài viết kỹ thuật gốc; tài liệu chính thức chỉ dùng để đối chiếu hành vi runtime và các ranh giới an toàn. Không lấy logger hay middleware hiện có làm mẫu, không đánh giá runtime hiện tại và không thay đổi code.

## Kết luận

Bắt đầu bằng `logging` chuẩn của Python, một cấu hình cho mỗi process, JSON một dòng mỗi sự kiện trong production, và **một bản ghi tổng kết cho mỗi HTTP request mà ứng dụng quan sát được**. Giữ log sự kiện ứng dụng riêng khi nó giúp giải thích điều bản ghi HTTP không thể nói. Đưa log ra stdout để runtime thu gom; không để mỗi worker tự rotate file chung hay gửi log đồng bộ tới backend. Thêm `structlog` hoặc OpenTelemetry khi chúng giải quyết một nhu cầu quan sát cụ thể, không phải để đạt một danh sách tùy chọn “production”.

## Bài viết gốc nói gì?

| Nguồn | Quan sát hoặc luận điểm của tác giả | Áp dụng cho starter |
| --- | --- | --- |
| [Stripe Engineering — Canonical log lines](https://stripe.com/blog/canonical-log-lines) | Stripe gom các dữ kiện về một request vào canonical log line và vẫn giữ các log chẩn đoán thông thường. Bài viết minh họa cách truy vấn độ trễ theo endpoint và điều tra rate limiting mà không phải ráp nhiều dòng. | Một bản ghi tổng kết, có field ổn định, hữu ích hơn mặc định ghi `request started` và `request finished` thành hai dòng. Không sao chép các field nhận dạng khách hàng trong ví dụ của Stripe. |
| [Honeycomb — How Are Structured Logs Different From Events?](https://www.honeycomb.io/blog/how-are-structured-logs-different-from-events) | JSON chỉ là định dạng. Một event hữu ích còn phải đại diện cho một đơn vị công việc và chứa đủ ngữ cảnh để trả lời câu hỏi vận hành. | Chọn field theo câu hỏi thực tế: route nào chậm, lỗi gì, release nào bị ảnh hưởng. Không biến “wide event” thành ghi toàn bộ dữ liệu request. Đây là quan điểm của một nhà cung cấp observability, không phải benchmark trung lập. |
| [The Twelve-Factor App — Logs](https://12factor.net/logs) | Ứng dụng phát luồng sự kiện ra stdout; môi trường chạy thu gom, định tuyến và lưu trữ. | Dùng một đầu ra dễ thu gom cho mọi worker. Rotating files, retention và quyền truy cập không phải cấu hình của logger ứng dụng. Bài viết nêu một mô hình vận hành, không bảo đảm stdout không block hoặc không mất log. |

Các nguồn này hỗ trợ cách thiết kế **sự kiện và quyền sở hữu luồng log**. Chúng không chứng minh thư viện nào nhanh nhất, giới hạn queue bao nhiêu là đủ, hay mức retention nào phù hợp với mọi hệ thống.

## Thiết kế tối thiểu đề xuất

### 1. Cấu hình logger và phân quyền phát log

- Cấu hình logging ở entrypoint triển khai, có hiệu lực một lần trong mỗi worker; module nghiệp vụ chỉ lấy logger theo tên module, không gắn handler khi import. Định tuyến rõ `app.*`, `uvicorn.error` và logger thư viện. Dùng một handler chung qua propagation, hoặc một handler riêng với propagation tắt; không gắn cùng đường xuất ở cả logger con và cha. Đối chiếu [Python Logging Cookbook](https://docs.python.org/3/howto/logging-cookbook.html).
- Production dùng JSON Lines với timestamp UTC, level, tên logger, tên sự kiện, service và release/version; có thể thêm worker PID để điều tra restart. Local có thể dùng text dễ đọc nhưng giữ cùng tên sự kiện. Một stack trace, nếu được phép ghi, là giá trị trong JSON đã escape, không phải nhiều dòng vật lý.
- Nếu middleware của app sở hữu HTTP access event, tắt **riêng** access log mặc định bằng `--no-access-log`; giữ log vòng đời và lỗi server. Không tắt `uvicorn.error` để chữa trùng traceback. Kiểm tra đường đi từng exception và chọn nơi phát traceback cho cùng một lỗi; access summary và error event là hai bản ghi khác mục đích, cùng correlation ID nếu context khả dụng. [Uvicorn Settings](https://uvicorn.dev/settings/) xác nhận cờ access log, logging config và worker count là thiết lập riêng.

### 2. Hợp đồng access event và correlation

- Đề xuất event `http.request.completed` với `request_id`, `method`, `route`, `status_code`, `duration_ms` và `outcome`. Dùng **route template** như `/items/{id}`, không dùng raw path hoặc query. Với request không match route, dùng giá trị cố định hoặc bỏ field. Đo elapsed time bằng đồng hồ monotonic và ghi rõ điểm kết thúc.
- Nếu cần ngữ nghĩa “hoàn tất response”, quan sát thông điệp ASGI body cuối; không gọi thời điểm gửi headers là tổng thời lượng stream. Xác định riêng disconnect, lỗi trước khi gửi headers và lỗi sau khi đã gửi headers. Ví dụ, stream lỗi sau status 200 có thể giữ `status_code=200` đã gửi nhưng đánh dấu `outcome=error`; không bịa status nếu chưa quan sát được. Lỗi startup, proxy từ chối request và worker bị kill nằm ngoài bảo đảm của access logger ứng dụng. Kiểm chứng thứ tự middleware và giới hạn `ContextVar` của `BaseHTTPMiddleware` theo [Starlette Middleware](https://starlette.dev/middleware/); ưu tiên pure ASGI khi cần kiểm soát context và vòng đời response.
- Tạo `request_id` nội bộ tại biên. Chỉ nhận ID upstream nếu đi qua proxy tin cậy và thỏa hợp đồng độ dài/ký tự; không dùng nó làm thông tin xác thực. Trả ID về client nếu đó là hợp đồng hỗ trợ. Nếu cần tự động gắn ID vào log nghiệp vụ, bind context theo request và reset trong `finally`; với job nền, truyền context có chủ đích thay vì giả định nó sống theo request. Xem [Python Logging Cookbook — contextvars](https://docs.python.org/3/howto/logging-cookbook.html#use-of-contextvars).
- `trace_id` và `span_id` là thông tin của distributed tracing, không đồng nghĩa với `request_id`. Thêm chúng khi instrumentation có trace context hợp lệ; không ghi nguyên header hay tự coi một request ID là W3C trace context. Xem [W3C Trace Context](https://www.w3.org/TR/trace-context/).

### 3. Dữ liệu và lỗi đi qua log

- Dùng allowlist các field có mục đích vận hành. Mặc định không ghi request/response body, query string, raw URL, `Authorization`, cookie, token, password, DSN hoặc dữ liệu cá nhân. Kiểm tra cả log dependency và log exception: message, exception chain và locals có thể mang payload dù access event đã sạch; chỉ ghi chi tiết đã đánh giá an toàn, không dump locals. Redaction là lớp bổ sung, không thay cho việc tránh thu thập ngay từ đầu. Đối chiếu [OWASP Logging Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html).
- `INFO` cho vận hành bình thường và access summary; `WARNING` cho tình huống cần theo dõi; `ERROR` cho failure cần điều tra. Không tự động biến mọi 4xx thành traceback. Với 5xx ngoài dự kiến, ghi diagnostic an toàn một lần ở boundary được chọn, nối với access event bằng ID. Log không thay báo cáo lỗi cho client. Nếu cần audit có yêu cầu pháp lý hoặc đảm bảo giao nhận, thiết kế luồng audit riêng; không xem stdout thông thường như audit trail.

### 4. Thu gom và backpressure

- Runtime/collector chịu trách nhiệm bắt stdout/stderr của mỗi worker, định tuyến, kiểm soát truy cập, lưu giữ và giám sát độ trễ/mất log. Không dùng `RotatingFileHandler` chung giữa các worker: [Python Logging Cookbook](https://docs.python.org/3/howto/logging-cookbook.html#logging-to-a-single-file-from-multiple-processes) nêu rõ ghi cùng file từ nhiều process không được hỗ trợ trực tiếp.
- Đo p95/p99 và tốc độ phát log trước khi thêm queue. Nếu sink chậm ảnh hưởng event loop, cân nhắc hàng đợi **hữu hạn** theo worker, đưa I/O chậm sang listener, quy định khi đầy được bỏ gì, đo số bản ghi mất và đặt deadline drain khi shutdown. Không biến queue vô hạn thành bộ đệm RAM; cũng không hứa không mất dữ liệu khi worker bị kill. Việc dùng queue không tự chuyển toàn bộ chi phí tạo record/format ra khỏi request path. Đối chiếu [Python Cookbook — blocking handlers](https://docs.python.org/3/howto/logging-cookbook.html#dealing-with-handlers-that-block).

## Khi nào nên thêm công cụ?

| Lựa chọn | Khi phù hợp | Chưa cần nếu |
| --- | --- | --- |
| `logging` chuẩn + JSON formatter | Một service, schema nhỏ, cần phối hợp log server/thư viện. Đây là lựa chọn mặc định đề xuất. | Không nên tự xây formatter phức tạp nếu đã có nhu cầu enrich/redact qua nhiều tầng. |
| `structlog` | Nhiều module cần bind context và áp dụng chung pipeline xử lý sự kiện; lợi ích là chuẩn hóa cách tạo event. | Số field ít, một cấu hình logging chuẩn đã đáp ứng; thêm thư viện không tự giải quyết propagation, trùng handler hay retention. |
| OpenTelemetry | Có nhiều service, cần nối log với spans hoặc đã có collector/chuẩn telemetry chung. | Một app chỉ cần truy theo request ID. Có thể bổ sung correlation sau mà không thay schema HTTP event cốt lõi. |

Bảng trên là **tiêu chí chọn**, không phải so sánh benchmark hay hướng dẫn tích hợp phiên bản cụ thể. Nếu triển khai, xác nhận API và khả năng tương thích với các phiên bản đã khóa trước khi chọn phụ thuộc.

## Tiêu chí nghiệm thu khi triển khai

1. Khởi động ít nhất hai worker, gửi request đồng thời: JSON parse được từng dòng, đúng kiểu dữ liệu, context không lẫn giữa request, không nhân bản handler sau restart. Kiểm tra output thật mà runtime thu gom, không chỉ logger mock.
2. Với 2xx, validation 422, 404 chưa match và 500 bất ngờ: đúng một access event trong phạm vi app, không đồng thời có access event mặc định trùng; status/route/duration đúng hợp đồng. Với streaming và disconnect, test riêng điểm kết thúc và outcome. Một lỗi 500 có tối đa một traceback chẩn đoán theo chính sách, vẫn giữ lỗi startup/protocol riêng.
3. Dùng giá trị sentinel giả trong query, path, header, body và exception; xác nhận không xuất hiện trong **toàn bộ output** của app, server và dependency. Kiểm tra ID upstream không hợp lệ bị thay thế, không bị ghi lại nguyên văn.
4. Làm chậm hoặc gián đoạn sink trong môi trường thử nghiệm; đo ảnh hưởng đến request, kiểm tra chính sách queue/drop/drain nếu có. Xác nhận runtime thật thu được log của mọi worker và đội vận hành đã chốt quyền truy cập, retention cùng cảnh báo mất log.

Báo cáo là đề xuất thiết kế và tiêu chí nghiệm thu, không xác nhận starter hiện tại đã đạt các tiêu chí này. Không chạy app, load test hay thu thập production logs trong đợt nghiên cứu.
