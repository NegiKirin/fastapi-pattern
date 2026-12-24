# FastAPI starter

Requires Python 3.12+, uv, and a PostgreSQL database for the app. From this directory, copy `.env.example` to `.env` and set `DATABASE_URL` to the database you provisioned. Use a `postgresql+asyncpg://` URL. Real environment variables override `.env`. Keep `.env` private.

```sh
uv sync --locked
uv run --locked alembic upgrade head
uv run --locked uvicorn app.main:app --host 127.0.0.1 --log-config logging.json --no-access-log
```

```sh
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:8000/ready
curl -fsS -H 'Content-Type: application/json' -d '{"name":"Notebook"}' http://127.0.0.1:8000/api/v1/items
```

Use the returned `data.id` with `GET /api/v1/items/{id}`. `/health` is liveness; `/ready` checks database connectivity within `READINESS_TIMEOUT` seconds and returns `503` if unavailable. Readiness does not check the schema version. Run migrations as a separate deployment step before starting API workers. `/docs` shows the HTTP contract.

The item example uses router → service → repository. The write use case commits before returning `201`; the request owns the session and the app lifespan owns the connection pool. The example has no authentication; do not expose it publicly as-is.

## Production logging

Use the launch command above for JSON Lines on stdout in every worker. Set `LOG_SERVICE_NAME` in the process environment to identify the deployment (default `fastapi`). Set worker count to suit the deployment. Keep `--no-access-log` to avoid generating a second HTTP record with a raw URL. The bundled config also discards Uvicorn access records if the flag is omitted; server lifecycle and unrelated errors remain enabled.

`http.request.completed` records the server-generated `request_id` (also returned as `X-Request-ID`), method, matched route template, observed status, elapsed milliseconds, and outcome. Unmatched routes use `-`; status is null if no headers were sent. Duration ends at the final body send when observed, or at application exit otherwise. An interrupted stream can report `error` with an already-sent 200. A worker killed before logging, or a request rejected before reaching the app, need not produce an application record.

`http.request.error` correlates an unexpected failure without recording its message or locals. Use `logging.getLogger(__name__)` in application modules and avoid putting credentials or request payloads into messages; the formatter does not sanitize arbitrary third-party messages. The deployment runtime owns collection, retention, access control and monitoring for dropped logs. Test sink backpressure under representative load before adding buffering.

## HTTP middleware

CORS and Trusted Host are disabled independently when their lists are empty. Set JSON arrays in the environment or `.env` to enable them:

```dotenv
CORS_ORIGINS=["https://frontend.example","http://localhost:3000"]
TRUSTED_HOSTS=["api.example","localhost"]
```

Use exact browser origins: include the scheme and any non-default port; omit the trailing slash, path, query and fragment. The starter allows `GET` and `POST`, including JSON preflight, and exposes `X-Request-ID` to allowed origins. It does not enable credentialed CORS or custom request headers. CORS does not replace authentication or CSRF protection.

For `TRUSTED_HOSTS`, use exact lowercase DNS names or IPv4 addresses without ports, wildcards, or URLs. The policy checks the hostname, not the request port. Include the host sent by health probes and preserved by the proxy. Invalid hosts receive `400` before CORS preflight, with no `www` redirect. Request logging and request IDs cover both early responses and FastAPI fallback `500` responses; the latter have CORS headers for allowed origins.

At deployment, terminate TLS and configure HTTPS redirects at the edge. Restrict access to the app listener. Configure Uvicorn to trust forwarded headers only from known proxy IPs or networks, and have the edge strip client-supplied forwarding headers before setting its own. Set body and request-rate limits at the edge based on the API's payloads and traffic. The starter does not choose those policies for you.

## Lint, format, and architecture

From the starter root, run these checks before release:

```sh
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked lint-imports --no-cache
```

Ruff checks Python code and formatting. Import Linter checks static dependency boundaries declared in `pyproject.toml`: routers and middleware do not import persistence directly, services do not import database models or drivers directly, and persistence does not depend on use cases or HTTP. Keep repository wiring in a dependency provider such as `app/api/v1/deps.py`; a router can import that provider without importing the repository itself.

The router contract covers `app.api.<version>.routers` packages and their submodules, so `app.api.v2.routers` needs no config change. Keep `__init__.py` in application packages so the linter scans them. Add routers outside this layout to the contract explicitly.

Run `lint-imports` separately from pytest. It checks the project's static imports without starting the app or connecting to PostgreSQL; it does not verify business logic, transaction ownership, or dynamic imports.

To apply safe Ruff fixes locally, run `uv run --locked ruff check --fix .` followed by `uv run --locked ruff format .`, then review the diff. Ruff and Import Linter are development dependencies omitted by `uv sync --locked --no-dev`.

## Tests and migrations

For production release gates, rolling upgrades, recovery, and the opt-in migration suite, see the [PostgreSQL migration runbook](migrations/README.md).

Use a **separate, disposable** database for database integration tests. With `TEST_DATABASE_URL` exported and pointing to that database:

```sh
MIGRATION_DATABASE_URL="$TEST_DATABASE_URL" uv run --locked alembic upgrade head
MIGRATION_DATABASE_URL="$TEST_DATABASE_URL" uv run --locked alembic check
uv run --locked pytest --cov=app --cov-fail-under=80
```

The persistence test writes an item and reads it using a fresh app and pool. Drop the disposable test database when finished. Without `TEST_DATABASE_URL`, the persistence test is skipped; run `uv run --locked pytest` for the remaining tests.

When changing the model, generate a candidate revision with `uv run --locked alembic revision --autogenerate -m 'describe schema change'`, review it, then apply it. Init only copies files; it never creates a database or runs migrations.
