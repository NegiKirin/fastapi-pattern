# Audit Import Linter và hướng mở rộng kiến trúc

## Kết luận ngắn

Bốn contract `forbidden` đã merge trong [`template/pyproject.toml`](../../template/pyproject.toml) tạo một hàng rào tĩnh hữu ích cho starter:

1. router/middleware không đi thẳng vào persistence;
2. service và persistence không phụ thuộc HTTP hoặc app wiring;
3. persistence không import service;
4. service không import model hoặc driver database.

Nên **giữ bốn contract**, giữ nguyên wiring qua `app/api/v1/deps.py` và import `Item` hiện có, đồng thời đổi contract router sang một biểu thức phủ các version router tương lai. Đây là thay đổi ưu tiên cao nhất vì contract hiện tại chỉ nêu `app.api.v1.routers`.

Import Linter là kiểm tra đồ thị import tĩnh, không phải kiểm tra hành vi API. Merge gate nên yêu cầu lệnh `lint-imports` pass cùng với test hành vi và các kiểm tra Ruff; không nên dùng một loại kiểm tra để thay thế loại kia.

## Phạm vi và bằng chứng

Bản audit này dựa trên:

- bốn contract hiện có trong [`template/pyproject.toml`](../../template/pyproject.toml#L32-L60);
- hướng dẫn chạy lint và giới hạn của nó trong [`template/README.md`](../../template/README.md#L44-L58);
- quy tắc boundary router/dependency trong [`references/architecture.md`](../../references/architecture.md#L263-L269);
- tài liệu chính thức Import Linter về [forbidden contracts](https://import-linter.readthedocs.io/en/stable/contract_types/#forbidden), [wildcards](https://import-linter.readthedocs.io/en/stable/contract_types/#wildcards), [shared options](https://import-linter.readthedocs.io/en/stable/contract_types/#options-used-by-multiple-contracts), và mã CLI chính thức về [exit status](https://github.com/import-linter/import-linter/blob/main/src/importlinter/cli.py).

Các kết quả fixture dưới đây là probe cục bộ trên bản copy tạm sạch với Python 3.12 và dependency đã khóa. Chúng không phải test thêm vào repository.

## Audit bốn contract đã merge

| Contract | Bảo vệ được | Giới hạn cần biết |
| --- | --- | --- |
| Routers and middleware → forbidden persistence | chặn import từ `app.repositories`, `app.models`, `sqlalchemy`, `asyncpg` | source hiện chỉ là `app.api.v1.routers`; router version mới không tự được phủ. `allow_indirect_imports = true` chỉ nới import gián tiếp, không biến contract thành kiểm tra hành vi. |
| Services and persistence → forbidden HTTP/wiring | tách use case/persistence khỏi `app.api`, `app.core.dependencies`, `app.main`, schema và FastAPI/Starlette | `app.api` là boundary rộng; cần tránh biến ngoại lệ wiring hợp lệ thành lỗi. |
| Persistence → services | ngăn chiều ngược từ repository/model vào service | không chứng minh transaction ownership, SQL đúng, hay kết quả endpoint. |
| Services → models/drivers | giữ service không phụ thuộc ORM/driver trực tiếp | `allow_indirect_imports = true` vẫn cho phép dependency gián tiếp; đó là chủ ý phù hợp khi service gọi abstraction repository. |

Wiring hiện tại cần được giữ: router import provider từ `app.api.v1.deps`, còn `deps.py` tạo `ItemRepository` và `ItemService`. `Item` được định nghĩa trong `app.repositories.items` và service hiện import kiểu đó; phải giữ import này, không chuyển `Item` ra khỏi repository hay xóa import chỉ để làm lint xanh.

## Wildcard: hành vi đã xác minh và giới hạn

Theo tài liệu chính thức, wildcard phải thay thế **toàn bộ một segment module**:

- `*` khớp một module level, không bao gồm các subpackage bên dưới module đó.
- `**` khớp các descendants ở mọi độ sâu.
- `foo*` không hợp lệ vì wildcard không thay thế cả segment.

Ví dụ khuyến nghị cho router versions là:

```toml
source_modules = ["app.api.*.routers"]
```

Biểu thức này khớp `app.api.v1.routers`, `app.api.v2.routers`, v.v. nhưng vẫn không tự khớp `app.api.v2.routers.items` nếu source được hiểu ở mức module đơn; quy tắc package/descendant của contract phải được tính cùng `as_packages` mặc định. Tài liệu forbidden nói source module mặc định được xử lý như package, nên descendants của package source được bao gồm. Vì vậy không cần viết `.**` thêm vào một source package; tài liệu cũng khuyến cáo tránh expression kết thúc bằng `.**` khi `as_packages` bật.

Probe cục bộ xác minh các giới hạn quan trọng:

- Với config bốn contract không đổi và fixture `app.api.v2.routers.items` import `app.repositories.items`, lint **pass** khi chỉ có `app.api.v1.routers` trong source. Đây là bằng chứng contract hẹp bỏ sót version mới.
- Đổi riêng source router thành `app.api.*.routers` thì cùng fixture **fail** và báo dòng import vi phạm. Đây là lựa chọn mở rộng phù hợp.
- `app.api.*.handlers` không có module khớp vẫn **pass**. Vì vậy không được coi một wildcard source không match là bằng chứng đã có boundary; nó có thể đang kiểm tra tập rỗng.
- Xóa riêng `app/api/v2/routers/__init__.py` khỏi fixture làm import v2 biến mất khỏi đồ thị và lint **pass**. Kết quả này củng cố giới hạn operational: package marker ảnh hưởng những gì Import Linter quét; README hiện tại đã yêu cầu giữ `__init__.py` trong application packages.

Tài liệu chính thức không quy định trong phần forbidden được tra cứu rằng source/forbidden pattern không match hoặc package được nêu nhưng không tồn tại sẽ fail. Do đó báo cáo này **không khẳng định** missing package sẽ bị từ chối. Nếu muốn policy “module mới phải được đăng ký” thì cần một test/kiểm tra riêng hoặc fixture xác minh hành vi đó, không suy ra từ wildcard.

## Ba lớp kiểm tra không thay thế nhau

### 1. Static architecture check

`lint-imports` đọc đồ thị import và đối chiếu contract. Nó bắt được vi phạm boundary ngay cả khi endpoint chưa được gọi, không cần khởi động app hoặc kết nối PostgreSQL. CLI chính thức trả exit status `0` khi tất cả contract pass và `1` khi có contract fail.

Nó **không** kiểm tra:

- response/status/validation của endpoint;
- business rule hoặc lỗi 404;
- transaction ownership và rollback;
- dynamic imports không hiện trong đồ thị được quét;
- dependency runtime chỉ lộ ra khi app chạy.

### 2. Behavior tests

Unit/integration tests xác minh service, dependency override, response envelope và lỗi HTTP tại boundary sở hữu hành vi. Chúng có thể pass dù có import sai tầng, vì test thường không đi qua mọi module hoặc không đánh giá kiến trúc. Ngược lại, lint có thể pass dù query, transaction hoặc response sai.

### 3. Ruff và format

Ruff bắt lỗi/style/import hygiene theo cấu hình hiện có; nó không hiểu ý nghĩa “router không được import repository” như một contract đồ thị. Format pass cũng không chứng minh kiến trúc hay behavior.

## Pass/fail examples có giới hạn

| Tình huống | Static lint | Behavior tests | Ý nghĩa |
| --- | --- | --- | --- |
| `v1` router đi qua `deps.py`; provider tạo repository/service | pass | có thể pass | boundary đúng theo starter; giữ wiring này. |
| thêm `v2/routers/items.py` import trực tiếp `app.repositories.items`, nhưng contract vẫn chỉ có `v1` | pass | có thể pass | false negative của contract hẹp; probe đã tái hiện. |
| cùng vi phạm, source đổi thành `app.api.*.routers` | fail, exit `1` | có thể vẫn pass | static gate bắt boundary trước khi merge. |
| wildcard `app.api.*.handlers` không match package nào | pass | không liên quan | pass không chứng minh source có coverage. |
| bỏ `v2/routers/__init__.py` | pass trong probe | không liên quan | graph scan không còn thấy fixture theo cách probe tạo ra; package markers là điều kiện vận hành. |
| service trả sai response hoặc repository commit sai transaction nhưng import boundary đúng | pass | fail nếu test phủ hành vi | cần behavior tests; lint không thể thay thế. |

## Đề xuất thay đổi theo ưu tiên

### P0 — phủ router versions mà không phá wiring

Đổi source của contract đầu tiên từ:

```toml
source_modules = ["app.api.v1.routers", "app.middleware"]
```

sang dạng phủ version:

```toml
source_modules = ["app.api.*.routers", "app.middleware"]
```

Giữ nguyên `forbidden_modules` và `allow_indirect_imports`. Cách này đã được probe xác minh bắt direct import xấu từ v2. Không đổi `app/api/v1/deps.py`, không chuyển `Item` khỏi `app.repositories.items` và không nới forbidden set chỉ để làm pass.

Khi thêm router package mới, luôn thêm package markers (`__init__.py`) và chạy lint. Với router nằm ngoài pattern `app.api.<version>.routers`, cần quyết định rõ có thuộc boundary này không; đừng giả định wildcard sẽ bắt mọi đường dẫn.

### P1 — thêm regression coverage cho contract, nếu muốn chống cấu hình bị thu hẹp

Một fixture test tối thiểu nên dựng package version thứ hai và assert lệnh lint fail với direct import tới repository. Test cũng nên giữ case không match để ghi nhận rằng wildcard rỗng pass, tránh biến kết quả đó thành policy ngầm. Đây là test cho cấu hình/linter integration, không thay thế behavior suite.

### P2 — cân nhắc boundary rộng hơn sau khi có nhu cầu thật

Có thể dùng source rộng như `app.api` và cho phép đúng các import wiring cần thiết bằng `ignored_imports`. Probe với config direct-only cho thấy cách này bắt vi phạm v2 và báo các ignore được chấp nhận; nhưng nó có chi phí bảo trì cao hơn vì mỗi ngoại lệ phải được khai báo và rà soát. Không ưu tiên cách này cho starter khi mục tiêu cụ thể là router versions.

## Merge gate được đề xuất

Một merge thay đổi code application chỉ đạt gate khi cả ba nhóm sau pass:

```sh
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked lint-imports --no-cache
uv run --locked pytest
```

Lệnh Import Linter nên là **required check** riêng trong CI/merge protection, không chỉ là ghi chú trong README. Tài liệu GitHub chính thức về [branch protection](https://docs.github.com/en/rest/branches/branch-protection) mô tả `required_status_checks` với `strict`, `contexts` và `checks`; `strict` yêu cầu branch cập nhật trước khi merge. Repository hiện mô tả các lệnh là checks cần chạy trước release và nói rõ Import Linter không nằm trong pytest; báo cáo này không suy ra rằng branch protection/CI đã cấu hình gate đó. Nếu dự án chưa có CI cho các lệnh trên, ưu tiên tiếp theo là tạo required check tương ứng thay vì dựa vào việc developer nhớ chạy thủ công.

Gate này vẫn không thay thế integration test dùng database disposable hoặc smoke test. Nó chỉ bảo đảm kiến trúc tĩnh không bị regress trong lúc test bảo đảm hành vi HTTP và persistence.

## Sources

- Import Linter, contract types và wildcards: <https://import-linter.readthedocs.io/en/stable/contract_types/#forbidden>
- Import Linter, shared options và unmatched exception expressions: <https://import-linter.readthedocs.io/en/stable/contract_types/#options-used-by-multiple-contracts>
- Import Linter CLI exit codes: <https://github.com/import-linter/import-linter/blob/main/src/importlinter/cli.py>
- GitHub required status checks: <https://docs.github.com/en/rest/branches/branch-protection>
- Project contracts: [`template/pyproject.toml`](../../template/pyproject.toml)
- Project lint instructions and limitations: [`template/README.md`](../../template/README.md#lint-format-and-architecture)
- Project architecture boundary: [`references/architecture.md`](../../references/architecture.md#security-and-cors)
