# `pyproject.toml` cho FastAPI triển khai từ source

**Kết luận:** Cấu hình hiện tại là baseline phù hợp cho service chạy từ source bằng uv. Thay đổi ưu tiên là tách lệnh cài production khỏi lệnh dev; không cần thêm build backend. `uv.lock` đã khóa bộ dependency, nhưng không thay cho việc chọn phiên bản Python/uv của deployment, cập nhật bản vá hay kiểm thử trên nền tảng đích.

## Hiện trạng và khuyến nghị

| Hạng mục | Quan sát | Khuyến nghị |
| --- | --- | --- |
| Đóng gói | [`pyproject.toml`](../../template/pyproject.toml) có `[project]`, không có `[build-system]`; [`uv.lock`](../../template/uv.lock) ghi project là `virtual`. | **Giữ** mô hình chạy từ source. Có thể ghi `[tool.uv] package = false` để thể hiện chủ đích, nhưng không cần để deploy được. Chỉ thêm backend nếu cần phân phối wheel hoặc cài project như package. [uv: project configuration][uv-config]. |
| Python | `requires-python = ">=3.12"` là sàn tương thích; không chọn một bản Python cụ thể. | **Giữ** sàn nếu tiếp tục test 3.12; chọn một minor và patch đã vá, đã kiểm thử trong deployment. Nếu hỗ trợ nhiều minor, test từng minor được cam kết, không suy ra hỗ trợ mọi minor mới chỉ từ `>=`. Dùng `.python-version` nếu muốn mặc định nhất quán cho dev; pin interpreter tại nơi provision runtime. [PyPA: `requires-python`][pypa-project], [Python: vòng đời][python-status], [uv: Python versions][uv-python]. |
| Dev/runtime | `httpx2`, `pytest`, `pytest-cov` ở nhóm `dev`. [README](../../template/README.md) dùng `uv sync --locked` và `uv run --locked`. | **Đổi lệnh deploy** sang `uv sync --locked --no-dev`, sau đó chạy từ môi trường đã cài bằng `uv run --locked --no-sync` hoặc executable trong môi trường đó. uv chọn `dev` mặc định; một lần `uv run` có đồng bộ mà thiếu `--no-dev` có thể cài lại dev tools. Không chuyển dev group sang `[project.optional-dependencies]`: extras là metadata dành cho người dùng bản phân phối. [uv: lock/sync][uv-sync], [PyPA: dependency groups][pypa-groups]. |
| API và migration | Alembic nằm cùng dependency runtime; [runbook](../../template/migrations/README.md) đã tách **job** migration khỏi API startup. | **Giữ Alembic** trong baseline nếu hai job dùng cùng checkout và bộ dependency. Chỉ tách nhóm `migration` khi đã có hai môi trường cài riêng và chủ đích giảm dependency của API. Khi đó API chỉ sync base; migration dùng base **cộng** `--group migration`, không dùng `--only-group migration` vì lệnh đó bỏ base. Update runbook và bảo đảm suite migration có nhóm này. Tách dependency không thay cho tách database role hay job. [uv: dependency groups][uv-deps], [uv: sync][uv-sync]. |
| Contract của dependency | App gọi trực tiếp Starlette middleware và ASGI types, nhưng Starlette hiện đến qua FastAPI. `pydantic>=2` chưa giới hạn major tiếp theo. | **Đổi nhỏ khi sửa TOML:** khai báo `starlette` là dependency trực tiếp để phản ánh import; không pin một phiên bản Starlette độc lập với FastAPI. Có thể làm rõ major Pydantic đã chủ đích hỗ trợ (`>=2,<3`). Giữ `sqlalchemy[asyncio]>=2,<3` và `asyncpg` vì service dùng async SQLAlchemy và DSN asyncpg. Không thêm extras chỉ để có cấu hình trông đầy đủ. [App entrypoint](../../template/app/main.py), [FastAPI: versions][fastapi-versions], [PyPA: dependency metadata][pypa-project]. |
| Phiên bản và nâng cấp | `uv.lock` khóa cả dependency trực tiếp và bắc cầu. Ràng buộc TOML rộng hơn bộ phiên bản đã test. | **Giữ lockfile** cạnh TOML và review chúng cùng nhau. Cài với `--locked` để lỗi nếu lock không khớp metadata; `--frozen` dùng lock sẵn có mà không kiểm tra độ mới, nên không thay cho `--locked` ở bước kiểm tra release. Nâng có chủ đích, ví dụ `uv lock --upgrade-package fastapi`, review thay đổi bắc cầu và chạy lại tests. Dùng range hẹp hơn khi starter có contract tương thích rõ, không sao chép tất cả pin từ lock sang TOML. Khóa phiên bản uv trong quy trình provision; chỉ thêm `required-version` nếu muốn fail fast trên phiên bản uv không hỗ trợ (nó không tự cài uv). [uv: lock/sync][uv-sync], [uv: required-version][uv-settings], [FastAPI: versions][fastapi-versions]. |

Không cần thêm Ruff, Pyright, audit tool, build metadata hoặc pre-commit hook chỉ để gọi cấu hình là production. Nếu team dùng một công cụ làm release gate, khi đó mới khai báo và khóa công cụ trong nhóm dev phù hợp để mọi người chạy cùng phiên bản. Kiểm tra lock không phải audit dependency; lên lịch riêng cho việc theo dõi advisory, cập nhật lock và kiểm thử. Không cần thêm Docker hoặc CI để áp dụng các khuyến nghị này.

## TOML đề xuất nếu áp dụng

Đây là **bản đề xuất**, chưa áp dụng hay tạo lock mới. `package = false` chỉ ghi rõ mô hình triển khai; có thể bỏ nếu muốn giữ diff nhỏ nhất.

```toml
[project]
name = "fastapi-example"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = [
    "alembic",
    "asyncpg",
    "fastapi",
    "pydantic>=2,<3",
    "pydantic-settings",
    "sqlalchemy[asyncio]>=2,<3",
    "starlette",
    "uvicorn",
]

[dependency-groups]
dev = ["httpx2", "pytest", "pytest-cov"]

[tool.pytest.ini_options]
pythonpath = ["."]
testpaths = ["app/tests"]

[tool.uv]
package = false
```

Giữ nguyên dấu mốc `name = "fastapi-example"` trong TOML và project entry của lock: [initializer](../../scripts/init_project.mjs#L84) render hai tên cùng tiêu đề app. Sau khi sửa metadata, cập nhật lock một lần và kiểm tra cả template gốc lẫn project sinh ra có tên khác.

## Quy trình kiểm chứng khi triển khai

1. Pin Python/uv trong môi trường release. Từ thư mục source đã sinh, chạy `uv lock --check`, rồi `uv sync --locked --no-dev` trong môi trường mới. Kiểm tra app import được, dev tools không có và `uv run --locked --no-sync alembic heads` đọc được revision.
2. Khởi động app từ thư mục chứa `logging.json` bằng `uv run --locked --no-sync uvicorn app.main:app --host 127.0.0.1 --log-config logging.json --no-access-log` (loopback cho smoke test; binding production theo topology). Dùng một job riêng cho migration theo runbook; `/health` chỉ xác nhận liveness, không chứng minh migration hay kết nối DB.
3. Chạy suite đầy đủ trong môi trường dev, dùng PostgreSQL riêng cho các test opt-in. Đối với dữ liệu release thực tế, kiểm thử trên OS/kiến trúc và Python được deploy; lock hợp lệ không chứng minh mọi nền tảng đều có wheel hoặc runtime chạy được.
4. Chạy test initializer và lặp lại kiểm tra lock/cài đặt cho project sinh ra có tên khác, tốt nhất từ một đường dẫn có khoảng trắng.

## Bằng chứng trên cấu hình hiện tại

- uv `0.11.28`: `uv lock --directory template --offline --check` thành công. Cài mới `--offline --locked --no-dev` trên Python `3.12.3` cài 22 gói, không có `pytest`/`httpx2`; import app thành công, `alembic heads` trả `0001 (head)` và Uvicorn trên loopback trả `/health` `200` kèm request ID mà không gọi DB.
- Python `3.12.3` và `3.14.7`: mỗi lần chạy có **17 test pass, 4 test PostgreSQL opt-in skip**. Không kiểm tra bản vá Python production, không audit dependency, không truy cập database production.
- Ba test initializer pass. Project `example-service` sinh trong thư mục `my app` qua preview/apply cũng pass kiểm tra lock offline và cài mới `--no-dev`; tiêu đề app đã render đúng. Không thay đổi `pyproject.toml`, `uv.lock` hay lệnh deploy trong repo.

[uv-config]: https://docs.astral.sh/uv/concepts/projects/config/
[uv-sync]: https://docs.astral.sh/uv/concepts/projects/sync/
[uv-deps]: https://docs.astral.sh/uv/concepts/projects/dependencies/#dependency-groups
[uv-python]: https://docs.astral.sh/uv/concepts/python-versions/
[uv-settings]: https://docs.astral.sh/uv/reference/settings/#required-version
[pypa-project]: https://packaging.python.org/en/latest/specifications/pyproject-toml/
[pypa-groups]: https://packaging.python.org/en/latest/specifications/dependency-groups/
[python-status]: https://devguide.python.org/versions/
[fastapi-versions]: https://fastapi.tiangolo.com/deployment/versions/
