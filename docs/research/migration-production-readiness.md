# Đánh giá sẵn sàng production cho migration và rolling deploy

**Phạm vi:** starter trong `template/` của `fastapi-pattern`, với giả định đã được duyệt là PostgreSQL/FastAPI rolling deploy, có thời gian old + new cùng phục vụ, và cần xem xét cả database rỗng lẫn database đã có dữ liệu. Báo cáo này chỉ là nghiên cứu/runbook evidence; không thêm Docker, CI hay hạ tầng.

**Trạng thái source đã kiểm tra:** checkout hiện tại có `template/`, `references/` và các thay đổi tài liệu khác đang untracked/modified theo `git status`; các đường dẫn local trong báo cáo trỏ tới working tree, không giả định chúng đã có trong commit hay đã được publish. Báo cáo không dựa vào việc chạy app, migration, test, database hay network probe.

## Kết luận ngắn

Starter có nền tảng migration đúng hướng: `alembic.ini` trỏ tới `migrations`, `env.py` đưa `Base.metadata` vào Alembic, dùng async engine + `run_sync`, và README đã yêu cầu chạy `alembic upgrade head` như một bước riêng trước API workers. Revision hiện tại `0001_create_items` là **initial revision** (`down_revision = None`) tạo bảng `items`; nó chứng minh bootstrap cho database rỗng, không chứng minh nâng cấp một schema production đã tồn tại.

Để được coi là sẵn sàng cho rolling deploy, gap chính không phải “có Alembic hay chưa” mà là thiếu bằng chứng và quy ước cho **schema compatibility trong khoảng old + new**, **upgrade từ dữ liệu hiện có**, **lock/thời gian chạy của DDL**, và **cutover/rollback**. Với thay đổi tương lai, cần dùng chuỗi expand → backfill → switch → contract; không gộp thao tác phá vỡ tương thích vào migration đầu tiên của rollout.

## Bằng chứng tĩnh trong repository

| Quan sát | Bằng chứng | Ý nghĩa production |
| --- | --- | --- |
| Migration được chạy ngoài app startup | `template/README.md:17`, `template/README.md:33`; [`references/architecture.md:186–190`](../../references/architecture.md#schema-migrations-and-rollout) | Đúng với rolling deploy: một deployment step có thể migrate một lần trước khi đưa version mới vào traffic. Đây là quy ước tài liệu, chưa phải kiểm chứng deployment thực tế. |
| Alembic biết metadata của model | [`template/migrations/env.py`](../../template/migrations/env.py), dòng 9–15 | `target_metadata=Base.metadata` cho phép autogenerate/check so sánh model với schema. Không tự bảo đảm revision đúng hoặc an toàn. |
| Migrations dùng async PostgreSQL URL và `NullPool` | [`env.py`](../../template/migrations/env.py), dòng 19–25; [`config.py`](../../template/app/core/config.py), dòng 8–15 | Phù hợp với starter dùng `postgresql+asyncpg`; không giải quyết lock timeout, statement timeout, quyền migration hay orchestration. |
| Initial revision chỉ tạo `items(id UUID PK, name varchar(120) NOT NULL)` | [`0001_create_items.py`](../../template/migrations/versions/0001_create_items.py), dòng 6–22; [`models/items.py`](../../template/app/models/items.py), dòng 11–15 | Có thể kiểm tra bootstrap trên DB rỗng. Không có revision kế tiếp để kiểm tra data-preserving upgrade, rename, backfill, constraint hoặc index evolution. |
| App có `/health` và `/ready` | [`main.py`](../../template/app/main.py), dòng 46–58; [`template/README.md`](../../template/README.md), dòng 17 | `/ready` kiểm tra kết nối DB bằng `SELECT 1` và timeout, nhưng README nói rõ không kiểm tra schema version. Probe xanh không chứng minh migration đã chạy hoặc app version tương thích với schema. |
| App khởi tạo pool trong lifespan và dispose khi shutdown | [`main.py`](../../template/app/main.py), dòng 24–38 | Có điểm cleanup rõ ràng. Việc drain request, termination grace period và traffic switching vẫn thuộc runbook/infrastructure, không có trong starter. |
| Rollback của initial revision drop toàn bộ bảng | [`0001_create_items.py`](../../template/migrations/versions/0001_create_items.py), dòng 20–22 | `downgrade` là thao tác phá dữ liệu đối với `items`; không nên coi `alembic downgrade` là rollback production mặc định. Cần recovery/forward-fix được phê duyệt. |

Không có `GLOSSARY.md` hoặc `docs/adr/` trong checkout này; vì vậy không có glossary/ADR để đối chiếu trước khi viết báo cáo. Repo hiện có [architecture reference](../../references/architecture.md), trong đó đã ghi nguyên tắc chạy migration riêng, test schema deployed và giữ compatibility khi old/new overlap.

## Nguồn chính và điều chúng cho phép kết luận

### Alembic

- [Auto Generating Migrations](https://alembic.sqlalchemy.org/en/latest/autogenerate.html) nói `revision --autogenerate` tạo **candidate revision**, và luôn phải manually review/correct. Autogenerate không đáng tin cậy cho rename table/column; thường biểu diễn rename thành add/drop. Vì vậy acceptance không thể chỉ là `alembic check` hoặc diff model sạch: revision phải được review theo semantics dữ liệu.
- Cùng tài liệu mô tả `alembic check` chỉ so sánh và báo khi có upgrade operations mới, phù hợp làm kiểm tra drift; nó không chạy migration và không kiểm tra rolling compatibility.
- [Cookbook: Using Asyncio with Alembic](https://alembic.sqlalchemy.org/en/latest/cookbook.html#using-asyncio-with-alembic) xác nhận Alembic không cung cấp async API trực tiếp và pattern là gọi API đồng bộ qua `AsyncConnection.run_sync()`. Đây là điều `env.py` hiện đang làm; nguồn này không chứng minh nhiều worker chạy migration đồng thời là an toàn.

### PostgreSQL

- [Modifying Tables](https://www.postgresql.org/docs/current/ddl-alter.html) ghi thêm column với constant default không cần update từng row lúc `ALTER TABLE` chạy và có thể rất nhanh trên bảng lớn; volatile default có thể buộc update từng row. Nó cũng ghi constraint mới được kiểm tra ngay, và đổi kiểu column có thể convert dữ liệu/default/constraint rồi fail hoặc có kết quả bất ngờ.
- [`ALTER TABLE` reference](https://www.postgresql.org/docs/current/sql-altertable.html) ghi lock level mặc định là `ACCESS EXCLUSIVE` trừ khi subform nói khác; nhiều subcommand dùng lock nghiêm ngặt nhất. `ADD FOREIGN KEY` dùng `SHARE ROW EXCLUSIVE`; `VALIDATE CONSTRAINT` dùng `SHARE UPDATE EXCLUSIVE`. Do đó thời gian chờ lock và tác động lên traffic phải là acceptance, không chỉ là “migration command trả về 0”.
- Các nguồn PostgreSQL trên không nói rằng mọi DDL đều “online” hoặc mọi migration đều rollback được như nhau. Báo cáo này vì thế không suy diễn zero-downtime từ việc dùng PostgreSQL.

### FastAPI

- [Deployment Concepts](https://fastapi.tiangolo.com/deployment/concepts/) mô tả nhiều worker/process là các bản sao riêng, có bộ nhớ riêng; external process/platform chịu trách nhiệm replication, load balancing, restart và startup. Tài liệu cũng nêu các bước one-time initialization như database migration nên chạy một lần trước khi workers bắt đầu. Điều này củng cố ranh giới: migration là deployment/runbook, không phải side effect của mỗi API worker.
- `/ready` của starter chỉ là health check kết nối DB, không phải version gate. FastAPI deployment docs không cung cấp cơ chế schema compatibility; compatibility phải được thiết kế trong migration và release procedure.

### So sánh triển khai thực tế

- [Stripe Engineering: Online migrations](https://stripe.com/blog/online-migrations) mô tả một migration production khi traffic vẫn chạy qua các giai đoạn **dual writing → đổi toàn bộ read paths → đổi write paths → xoá dữ liệu cũ**. Stripe khuyến nghị backfill dữ liệu cũ, chạy old/new read path cùng lúc để so sánh và chỉ xoá legacy sau khi mọi consumer đã chuyển. Đây là kinh nghiệm engineering của Stripe, không phải quy tắc PostgreSQL hay bằng chứng rằng starter đã thực hiện các bước đó.
- Repo thực tế có mục tiêu gần với gap DDL của báo cáo: [`stripe/pg-schema-diff`](https://github.com/stripe/pg-schema-diff) là công cụ so sánh schema PostgreSQL và sinh plan; README của repo ghi plan được validate trước trên temporary database, mỗi statement có `statement_timeout` và `lock_timeout`, và một số thay đổi `NOT NULL` được staged bằng `NOT VALID`/validation. Đây là tham chiếu implementation bên ngoài, không phải dependency được thêm vào template; dùng nó để đối chiếu acceptance về timeout, plan validation và hazardous operations, không để suy ra app này đã có các cơ chế đó.
- Không lấy được [Yelp Engineering Blog](https://engineeringblog.yelp.com/2015/10/introducing-yelp-migrations.html) trong phiên vì máy chủ trả `403 Forbidden`; không dùng nội dung trang đó làm bằng chứng. Hai nguồn bên ngoài ở trên có thể truy cập được và đã được tách rõ khỏi quan sát tĩnh của repo.

## Mô hình rollout được khuyến nghị

### Database rỗng

Dùng cho bootstrap mới, không dùng làm proxy cho upgrade production:

1. Provision database và đặt `DATABASE_URL` đúng `postgresql+asyncpg://`.
2. Chạy `uv run --locked alembic upgrade head` trong **một migration job/process**.
3. Kiểm tra revision hiện tại và schema object kỳ vọng.
4. Chạy API version mới, sau đó kiểm tra `/health`, `/ready`, và một create/read item.

Acceptance: `upgrade head` thành công trên database rỗng; bảng `items` có đúng primary key và `name NOT NULL`; app mới phục vụ được sau migration. Đây mới là bootstrap acceptance của initial revision `0001`.

### Database đã có dữ liệu, old + new cùng chạy

Với mỗi schema change tương lai, tách thành các release có compatibility rõ ràng:

1. **Expand:** chỉ thêm cấu trúc nullable hoặc có default an toàn; không rename/drop cột cũ, không đổi kiểu khiến old binary không đọc được. Nếu cần constraint, cân nhắc `NOT VALID` rồi validate sau khi dữ liệu đã sạch theo PostgreSQL reference.
2. **Backfill:** chạy theo batch có giới hạn và quan sát được; giữ old/new đều đọc được trong thời gian backfill. Không giả định migration transaction ngắn nếu có scan/update lớn.
3. **Switch:** deploy code mới đọc/ghi cấu trúc mới nhưng còn fallback cần thiết; xác nhận old version vẫn chạy trong overlap window. Chỉ chuyển traffic sau khi migration và probe đạt.
4. **Contract:** ở một release sau, khi không còn old caller, bỏ fallback/cột/index cũ trong một migration riêng. Với thao tác phá dữ liệu, chuẩn bị backup/restore hoặc forward-fix trước khi chạy.

Acceptance tối thiểu cho từng bước:

- old binary hoạt động trên schema sau **expand**;
- new binary hoạt động trên schema sau expand và sau **backfill**;
- dữ liệu hiện có vẫn đọc được, không mất/đổi nghĩa ngoài kế hoạch;
- write path không tạo trạng thái mà một version còn lại không đọc được;
- lock acquisition, duration, rows affected và lỗi migration được ghi nhận;
- contract chỉ chạy sau khi chứng minh không còn old caller;
- rollback ứng dụng được mô tả riêng với rollback schema: nếu schema đã expand, quay binary cũ phải vẫn an toàn; không dùng `downgrade` phá dữ liệu như nút “undo”.

## Gaps ưu tiên và acceptance checks

### P0 — Chưa có bằng chứng old/new compatibility

**Gap:** chỉ có initial revision; không có fixture/schema cũ + dữ liệu đại diện, không có release pair old/new, không có migration test cho populated DB.

**Acceptance:** tạo một revision tiến hóa mẫu trong nhánh kiểm thử hoặc môi trường disposable, seed rows trước migration, chạy old app checks trên schema expand, chạy migration/backfill, chạy new app checks, rồi chứng minh dữ liệu invariant. Báo cáo kết quả kèm revision IDs và row counts. Không cần đưa Docker/CI vào starter để đạt điều này; đây là test/runbook evidence.

### P0 — DDL lock và thời gian chạy chưa được kiểm soát

**Gap:** code không đặt lock timeout/statement timeout cho migration và chưa có kế hoạch xử lý lock contention. PostgreSQL mặc định có thể yêu cầu `ACCESS EXCLUSIVE` cho nhiều `ALTER TABLE` forms.

**Acceptance:** trước release, phân loại từng statement theo PostgreSQL lock behavior; thử trên dataset gần production; đặt budget thời gian và hành vi khi không lấy được lock (fail fast/abort theo runbook), theo dõi blocking sessions. Nếu thao tác có rewrite/scan, tách khỏi DDL ngắn.

### P1 — Readiness chưa phải schema gate

**Gap:** `/ready` chỉ `SELECT 1`; README xác nhận không check schema version.

**Acceptance:** migration job thành công là gate bắt buộc trước traffic, hoặc thêm một schema compatibility check có version contract rõ ràng. Không dùng `/ready` hiện tại làm bằng chứng migration đã hoàn tất.

### P1 — Rollback và recovery chưa được định nghĩa

**Gap:** initial `downgrade` drop table; không có backup/restore, forward-fix, hoặc cutover abort procedure trong starter.

**Acceptance:** runbook phải ghi rõ khi nào dừng rollout, cách drain/route traffic, cách phục hồi dữ liệu, và vì sao app rollback không đồng nghĩa schema downgrade. Với destructive migration, yêu cầu backup/restore rehearsal hoặc recovery evidence trước approval.

### P2 — Autogenerate dễ tạo migration sai nghĩa

**Gap:** README cho phép generate candidate revision nhưng chưa ghi đầy đủ rename/data-backfill review ngay tại deployment procedure.

**Acceptance:** mọi generated revision có review checklist: rename, nullability, default, constraint, index, data backfill, lock impact, downgrade/recovery. `alembic check` chỉ là drift check bổ sung, không thay thế review.

## Ranh giới trách nhiệm

- **Template:** giữ `migrations/env.py`, initial revision, model/config và README đủ để khởi động đúng; không nên nhúng migration vào `create_app()` hay tự thêm Docker/CI khi yêu cầu không bao gồm chúng.
- **Runbook:** quy định thứ tự migrate → verify → deploy/shift traffic, overlap window, rollback ứng dụng, recovery/forward-fix, timeout và observability. Đây là phần gap cần được làm rõ cho production.
- **Infrastructure/platform:** single migration job/process, PostgreSQL provisioning/backups, lock monitoring, connection limits, traffic draining, process restart và rollout controller. FastAPI starter không thể chứng minh các điều này bằng source tĩnh.

## Giới hạn xác minh

Đã đọc source/config/docs thực tế trong checkout, gồm `template/alembic.ini`, `template/migrations/env.py`, `template/migrations/versions/0001_create_items.py`, model/settings/main/README và architecture reference. Không chạy app, test, Alembic, migration, PostgreSQL, Docker, CI hoặc live database theo yêu cầu. Không có truy cập vào deployment platform, dataset production, lock telemetry, backup/restore rehearsal hay old/new release binaries. Context7 đã hết quota trong phiên nên không thể dùng nó; các khẳng định bên ngoài repository trong báo cáo được đối chiếu bằng các trang chính thức Alembic, PostgreSQL và FastAPI đã dẫn liên kết trực tiếp ở trên. Không tìm thấy `GLOSSARY.md` hay `docs/adr/` để đọc.
