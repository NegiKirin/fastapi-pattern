# Middleware production readiness cho FastAPI

**Phạm vi:** nghiên cứu thiết kế và vận hành middleware cho FastAPI/Starlette, tập trung vào CORS opt-in rõ ràng, trusted hosts, thứ tự middleware (gồm fallback 500 và host trước preflight), cùng việc giao proxy/TLS/limits cho edge. Đây là báo cáo nghiên cứu và đề xuất acceptance; không đánh giá runtime hiện tại, không chạy app và không thay đổi code ngoài file này.

## Kết luận

1. **CORS nên là opt-in theo allowlist cụ thể.** Chỉ bật CORS khi API thực sự được gọi cross-origin; liệt kê origin, method và header cần thiết. Không dùng `allow_origins=["*"]` cùng credentialed browser requests. CORS là chính sách trình duyệt, không phải authentication hay authorization.
2. **Trusted Host là một kiểm tra độc lập với CORS.** Khi app có hostname công khai xác định, cấu hình `TrustedHostMiddleware` với allowlist tên host tuyệt đối hoặc wildcard subdomain có chủ đích; không để mặc định `*` trong production. Host nên được chặn trước khi request đi vào route và trước khi CORS tạo preflight response.
3. **CORS cần bọc lớp tạo fallback 500 của FastAPI.** `ServerErrorMiddleware` là lớp ngoài cùng của stack nội bộ Starlette, nhưng có thể được bọc bằng ASGI middleware. Nếu response đã bắt đầu gửi, không thể đổi status thành 500; vẫn giữ log và exception propagation.
4. **Thứ tự cho starter:** request logging/request ID → Trusted Host → CORS → stack FastAPI. Logging quan sát cả preflight, host bị từ chối và fallback 500. Host bị kiểm tra trước preflight; fallback 500 của FastAPI đi qua CORS.
5. **Proxy/TLS và giới hạn kết nối/request thuộc edge trước khi app.** Terminate TLS, xác thực trusted proxy và forwarded headers, giới hạn body/header/request rate/connection/timeouts ở ingress hoặc reverse proxy. Chỉ bật việc tin `X-Forwarded-*` cho proxy/network được xác định; nếu không, client có thể giả mạo scheme/host dùng cho redirect, URL sinh ra và policy.

## Bằng chứng từ nguồn chính

### CORS: explicit allowlist và credential boundary

FastAPI [CORS tutorial](https://fastapi.tiangolo.com/tutorial/cors/) giải thích rằng origin là tổ hợp scheme, domain và port; browser gửi preflight `OPTIONS` trước một số cross-origin requests; middleware cần quyết định origin, method và headers nào được phép. Tài liệu trình bày `CORSMiddleware` với `allow_origins`, `allow_methods`, `allow_headers` và `allow_credentials`, đồng thời cảnh báo wildcard không bao phủ các trường hợp cần credentials, Authorization hoặc cookie. Vì vậy cấu hình production nên bắt đầu bằng allowlist tường minh, không phải wildcard để “cho chạy”.

Starlette [CORSMiddleware source](https://github.com/encode/starlette/blob/master/starlette/middleware/cors.py) là nguồn sở hữu hành vi runtime hiện tại:

- Mặc định `allow_origins=()`, `allow_methods=("GET",)` và `allow_headers=()`; không có cross-origin permission nếu chưa opt-in.
- `OPTIONS` có `Origin` và `Access-Control-Request-Method` được xử lý như preflight và có thể kết thúc tại CORS middleware mà không đi vào app.
- Với allowlist cụ thể, response mirror origin được phép và thêm `Vary: Origin`; với credentials, wildcard origin không thể được dùng như permission cụ thể.
- Preflight thất bại trả 400 với lý do như origin/method/header không được phép. Đây là tín hiệu chẩn đoán, không thay thế test của browser/client.

CORS không xác thực caller. Nguồn chuẩn [Fetch Standard — CORS protocol and credentials](https://fetch.spec.whatwg.org/#http-cors-protocol) mô tả CORS là cơ chế browser kiểm soát việc đọc response; server vẫn phải tự thực hiện authentication/authorization và CSRF design phù hợp. Do đó acceptance không được coi `Access-Control-Allow-Origin` là security boundary cho non-browser clients.

**Khuyến nghị cấu hình:**

- `allow_origins`: các origin được phê duyệt, không lấy trực tiếp từ request và không dùng regex rộng hơn nhu cầu.
- `allow_methods`/`allow_headers`: chỉ các giá trị mà API thực sự sử dụng.
- `allow_credentials=True` chỉ khi có use case cookie/credential rõ ràng; khi đó origin phải cụ thể, đồng thời review CSRF.
- Không đưa origin development vào production mặc định. Dùng danh sách theo từng môi trường; danh sách rỗng nghĩa là tắt CORS. Nếu triển khai cần frontend cross-origin, kiểm tra allowlist như một điều kiện của rollout.

### Trusted Host và Host trước preflight

Starlette [TrustedHostMiddleware source](https://github.com/encode/starlette/blob/master/starlette/middleware/trustedhost.py) kiểm tra `Host` cho HTTP và WebSocket, từ chối host không hợp lệ bằng 400, và chỉ cho wildcard dạng `*.example.com` theo grammar của middleware. `allowed_hosts=None` dùng `*`; đây là default thuận tiện, không phải production hardening. `www_redirect` có thể redirect trường hợp `www.` tương ứng, nên URL/scheme và proxy configuration phải được kiểm thử cùng nhau.

HTTP semantics [RFC 9110, sections 7.2 and 7.2.1](https://www.rfc-editor.org/rfc/rfc9110.html#name-host-and-authority) định nghĩa Host/authority là dữ liệu định tuyến của request và yêu cầu server xử lý authority hợp lệ. Host header không nên được sử dụng để tự động chọn tenant, tạo absolute URL hoặc bypass allowlist nếu chưa có trust boundary.

**Vì sao host phải ở trước CORS preflight:** Starlette CORS có thể trả response ngay khi nhận `OPTIONS` với các header preflight mà không gọi lớp bên trong. Đặt Trusted Host **bên ngoài** CORS để host không được phép nhận `400` trước khi preflight được xử lý. Starter chỉ hỗ trợ hostname chính xác, không dùng wildcard hay `www` redirect.

### Middleware ordering và fallback 500

Starlette [Middleware documentation](https://www.starlette.io/middleware/) mô tả middleware stack có `ServerErrorMiddleware` ngoài cùng và `ExceptionMiddleware` bên trong; middleware được thêm vào app theo thứ tự ngược để outer layer bao được inner layer. Trang này cũng nêu `ServerErrorMiddleware` xử lý lỗi 500 và `ExceptionMiddleware` xử lý exception mapping cho route. Bản source chính thức hiện tại của [errors.py](https://github.com/encode/starlette/blob/master/starlette/middleware/errors.py) ghi rõ `ServerErrorMiddleware` “should generally be used to wrap everything else”, để unhandled exceptions ở bất kỳ nơi nào trong stack nhận được response 500 phù hợp.

Từ source đó, `ServerErrorMiddleware`:

- bắt exception từ inner app;
- dùng debug response hoặc configured/default 500 handler khi response chưa bắt đầu;
- vẫn re-raise exception để server log lỗi hoặc test client có thể nhận exception;
- không thể thay response nếu `http.response.start` đã được gửi.

**Thứ tự đề xuất ở cấp thiết kế:**

```text
RequestLogging (request ID + access log)
  TrustedHostMiddleware (opt-in, reject invalid host)
    CORSMiddleware (opt-in, preflight and response headers)
      FastAPI / ServerErrorMiddleware (safe fallback 500)
        FastAPI routes
```

Starlette khuyến nghị [bọc toàn app bằng CORS](https://starlette.dev/middleware/#corsmiddleware-global-enforcement) để header CORS có mặt trên response do `ServerErrorMiddleware` tạo. Với thứ tự trên, lỗi phát sinh trong chính các wrapper bên ngoài FastAPI không thuộc phạm vi fallback của FastAPI. Response do ingress hoặc Uvicorn tự tạo cũng không đi qua CORS của app.

**Acceptance middleware:**

- exception chưa xử lý trong FastAPI trước khi gửi response nhận fallback 500 an toàn, có CORS header nếu origin được phép;
- debug traceback không bật ở production;
- exception vẫn được log/re-raise theo policy, nhưng không tạo hai response;
- lỗi sau khi response bắt đầu được đánh dấu/quan sát như lỗi stream, không bịa thành một response 500 mới;
- host lạ bị 400 trước preflight; host hợp lệ + preflight hợp lệ mới nhận CORS 200;
- request không có `Origin` không bị coi là CORS request và vẫn chịu host/auth policy bình thường.

## Proxy, TLS và forwarded headers

FastAPI [Behind a Proxy](https://fastapi.tiangolo.com/advanced/behind-a-proxy/) mô tả mô hình TLS termination tại proxy, path prefix do proxy thêm và forwarded headers. App chỉ nên tin các forwarded headers khi biết request đến từ proxy tin cậy; FastAPI/Uvicorn có cơ chế cấu hình trusted proxy IP để quyết định khi nào dùng `X-Forwarded-Proto`/`X-Forwarded-For`. Nếu tin mọi peer, client có thể giả mạo scheme hoặc client IP.

FastAPI [HTTPS](https://fastapi.tiangolo.com/deployment/https/) phân định trách nhiệm: HTTPS certificate và renewal thường do external TLS termination proxy xử lý; application process thường nhận HTTP phía sau proxy. Điều này không làm mất yêu cầu cấu hình redirect/scheme đúng, kiểm soát forwarded headers và kiểm thử cookie/security headers ở edge.

Uvicorn [Settings — proxy headers](https://www.uvicorn.org/settings/) tài liệu hóa `--proxy-headers` và `--forwarded-allow-ips`: proxy headers chỉ được tin từ các IP được phép. Đây là cấu hình trust boundary, không nên bật một cách độc lập với topology. `--root-path` cũng phải khớp path prefix proxy nếu ứng dụng sinh URL/docs dưới prefix.

**Edge contract tối thiểu:**

- TLS certificate, TLS versions/ciphers, HTTP-to-HTTPS redirect và HSTS policy do platform/edge sở hữu; app không tự giả định request nội bộ là an toàn nếu proxy path có thể bị bypass.
- Chỉ expose app port tới ingress hoặc network đã định; không cho Internet đi thẳng vào app rồi vẫn tin forwarded headers.
- Proxy truyền scheme/host/client IP theo một contract duy nhất; strip header từ client trước khi set header chuẩn của proxy.
- Cấu hình trusted proxy addresses rõ ràng; test request trực tiếp (untrusted peer) không thể giả mạo `https` hoặc client IP.
- `Host` canonicalization, path prefix và redirect URL được test qua cả public URL và direct internal URL.

## Limits: đặt ở edge trước khi request tiêu tốn app

Các giới hạn rẻ và tổng quát nên đặt ở reverse proxy/ingress trước khi request đi qua Python worker: maximum request body, header size/count, URI size, concurrent connections, request rate/burst, upstream connect/read/send timeout, idle keep-alive và maximum request duration. Ví dụ, NGINX [ngx_http_core_module](https://nginx.org/en/docs/http/ngx_http_core_module.html) sở hữu các directive `client_max_body_size`, `large_client_header_buffers`, `client_header_timeout`, `client_body_timeout` và `keepalive_timeout`; NGINX [ngx_http_limit_req_module](https://nginx.org/en/docs/http/ngx_http_limit_req_module.html) mô tả rate limiting theo leaky bucket và burst. Đây là các giới hạn edge, không phải mặc định của FastAPI. Bài viết thực hành [Rate Limiting with NGINX](https://blog.nginx.org/blog/rate-limiting-nginx) minh họa cách cân nhắc giữa chấp nhận burst, delay và từ chối request; dùng tài liệu directive hiện hành để xác định hành vi chính xác, như lưu ý của biên tập viên ở đầu bài.

Edge limits không thay thế app-level validation:

- edge giới hạn kích thước và tốc độ tổng quát;
- FastAPI/Pydantic giới hạn semantics của payload, field length, pagination và resource fan-out;
- downstream (DB, queue, external API) có pool, timeout và concurrency budget riêng.

Không chọn số “production” chung cho mọi hệ thống. Đặt budget từ memory/CPU, timeout downstream, kích thước payload hợp lệ và SLO; đo rejected request, 408/413/429/502/504 và queue saturation. Các limit phải có test boundary (`limit-1`, `limit`, `limit+1`), body chậm, header lớn, burst và connection giữ idle.

## Mô hình ownership và cấu hình tối thiểu

| Concern | Edge/proxy | FastAPI/Starlette | Acceptance |
| --- | --- | --- | --- |
| TLS/certificate/renewal | Sở hữu | Nhận scheme đã trust | Public HTTPS, redirect, renewal và direct-origin bypass test |
| Forwarded headers | Strip/set tại proxy; allowlist proxy IP | Chỉ trust configured peers | Client không spoof scheme/IP/host |
| Host allowlist | Có thể canonicalize | `TrustedHostMiddleware` | Host lạ 400 trước preflight |
| Browser CORS | Có thể giữ preflight ở edge, nhưng policy nguồn phải thống nhất | Explicit origin/method/header allowlist | Allowed/disallowed origin + credential/CSRF tests |
| Fallback 500 | Gateway có 502/504 riêng | `ServerErrorMiddleware` | Unhandled exception có safe 500 và log |
| Body/header/rate/connection limits | Primary enforcement | Schema/resource limits bổ sung | Boundary, slowloris-like, burst và overload tests |

## Phạm vi chưa được chứng minh

Báo cáo không khẳng định starter hiện tại đã lắp các middleware hoặc edge controls này. Nó cũng không chọn giá trị limit cụ thể, không đánh giá WAF/CDN vendor, không coi CORS là auth, và không coi `X-Forwarded-*` là đáng tin nếu chưa xác định topology. Context7 đã hết quota khi được yêu cầu tra cứu FastAPI; các thông tin thư viện trong báo cáo được đối chiếu trực tiếp bằng tài liệu FastAPI/Uvicorn và source Starlette đã dẫn link.

## Nguồn

- FastAPI — [CORS (Cross-Origin Resource Sharing)](https://fastapi.tiangolo.com/tutorial/cors/)
- FastAPI — [Middleware](https://fastapi.tiangolo.com/tutorial/middleware/)
- FastAPI — [Behind a Proxy](https://fastapi.tiangolo.com/advanced/behind-a-proxy/)
- FastAPI — [HTTPS](https://fastapi.tiangolo.com/deployment/https/)
- Starlette — [Middleware](https://www.starlette.io/middleware/)
- Starlette source — [`ServerErrorMiddleware`](https://github.com/encode/starlette/blob/master/starlette/middleware/errors.py)
- Starlette source — [`CORSMiddleware`](https://github.com/encode/starlette/blob/master/starlette/middleware/cors.py)
- Starlette source — [`TrustedHostMiddleware`](https://github.com/encode/starlette/blob/master/starlette/middleware/trustedhost.py)
- Uvicorn — [Settings](https://www.uvicorn.org/settings/)
- WHATWG — [Fetch Standard, CORS protocol and credentials](https://fetch.spec.whatwg.org/#http-cors-protocol)
- IETF — [RFC 9110 HTTP Semantics](https://www.rfc-editor.org/rfc/rfc9110.html)
- NGINX — [`ngx_http_core_module`](https://nginx.org/en/docs/http/ngx_http_core_module.html)
- NGINX — [`ngx_http_limit_req_module`](https://nginx.org/en/docs/http/ngx_http_limit_req_module.html)
