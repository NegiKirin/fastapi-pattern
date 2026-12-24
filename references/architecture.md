# FastAPI Pattern Reference

Sources behind this reference:

- FastAPI bigger applications: https://fastapi.tiangolo.com/tutorial/bigger-applications/
- FastAPI lifespan: https://fastapi.tiangolo.com/advanced/events/
- FastAPI settings: https://fastapi.tiangolo.com/advanced/settings/
- FastAPI dependency overrides: https://fastapi.tiangolo.com/advanced/testing-dependencies/
- FastAPI CORS: https://fastapi.tiangolo.com/tutorial/cors/
- FastAPI OAuth2 scopes: https://fastapi.tiangolo.com/advanced/security/oauth2-scopes/
- FastAPI error handling: https://fastapi.tiangolo.com/tutorial/handling-errors/
- SQLAlchemy asyncio: https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html
- Pydantic Settings: https://docs.pydantic.dev/latest/concepts/pydantic_settings/
- Python logging: https://docs.python.org/3/library/logging.html
- SlowAPI: https://slowapi.readthedocs.io/en/latest/

## Project structure

This structure is a menu, not a checklist. Create optional folders only when the app needs them.

```text
app/
├── main.py
├── core/
│   ├── config.py
│   ├── dependencies.py
│   ├── constants.py
│   ├── logger.py
│   ├── security.py       # optional: auth/security helpers
│   └── limiter.py        # optional: rate limiting
├── api/
│   └── v1/
│       ├── router.py
│       ├── deps.py
│       └── routers/
│           └── <domain>.py
├── schemas/
│   ├── base.py
│   └── <domain>.py
├── models/               # optional: only if DB is used
│   ├── base.py
│   └── <domain>.py
├── services/             # optional: when business logic grows
│   ├── <domain>/
│   │   └── <domain>_service.py
│   └── <technical>/      # optional: cache, auth, ai, billing, etc.
│       └── <technical>_service.py
├── repositories/         # optional: when persistence logic needs isolation
│   ├── base.py
│   └── <domain>_repository.py
├── integrations/         # optional: only external systems the app uses
│   └── <provider>_client.py
├── exceptions/
│   ├── base.py
│   ├── handlers.py
│   └── <domain>.py       # optional: domain-specific errors
├── middleware/           # optional
│   └── request_logging.py
├── db/                   # optional: only if DB is used
│   ├── base.py
│   └── session.py
└── tests/
```

For the Alembic layout, `migrations/` is a sibling of `app/`, not a Python application layer:

```text
project/
├── app/
├── alembic.ini
└── migrations/
    ├── env.py
    ├── script.py.mako
    └── versions/
```

FastAPI's official bigger-applications guide shows splitting `main.py`, dependencies, and routers across multiple files with `APIRouter` and `include_router()`. Use that as the baseline, then add layers only when the app outgrows simple route modules.

## Layer responsibilities

### Router

- Defines HTTP path, method, status code, tags, dependencies, and response model.
- Accepts Pydantic request schemas.
- Uses `APIRouter`; group common dependencies at router/include level when useful.
- Delegates business work to a service or small function.

### Service

- Owns business rules and workflow.
- Calls repositories for persistence when repository separation exists.
- Calls technical services through dependency injection.
- Raises application errors independent of the HTTP contract.
- Do not create a service layer for tiny CRUD if it only forwards arguments.

### Repository

- Owns database access.
- Receives an `AsyncSession`; it does not create sessions.
- Uses SQLAlchemy async APIs.
- Does not know about HTTP, auth, or request schemas unless explicitly mapped.
- Add repositories only when query/persistence logic is repeated, complex, or needs isolated tests.

### Schema

- Owns request and response validation.
- Uses Pydantic v2.
- Keeps external API shape separate from database models.

### Dependency direction

| Module | Owns or calls | Keep out |
| --- | --- | --- |
| `main.py` | App factory, router registration, exception handlers, middleware, and composition of shared resources. | Feature decisions and use-case-specific queries. |
| `api/` | Request parsing, auth dependencies, service calls, and HTTP response mapping. Dependency providers may wire a service to a repository; handlers call the service. | Business workflows and direct driver calls in handlers. |
| `services/` | Use cases, business invariants, transaction coordination, and calls to injected repositories or integrations. | `Request`, `Depends`, response objects, and provider SDK details. |
| `repositories/` | Storage queries, writes, and mapping storage results. Use an injected session when backed by SQL. | Router imports, HTTP responses, and independent commits inside a multi-step use case. |
| `integrations/` | Provider calls, timeouts, and translation of provider results and errors. | Incoming request objects and HTTP response policy for this API. |
| `schemas/`, `models/` | HTTP input/output schemas and separate persistence mappings, respectively. | Injected dependencies and orchestration. |
| `middleware/` | Cross-cutting HTTP policy such as correlation IDs, logging, and CORS. | Feature workflows and direct repository access. |

The matrix applies to responsibilities, not folder spelling. A stateless `/health` can live at the HTTP boundary. The [starter](../template/README.md) uses a small item service and an async PostgreSQL repository to illustrate the direction; neither a repository interface nor the starter's storage choice is mandatory.

When changing imports or adding a router package, follow the starter's [architecture lint instructions](../template/README.md#lint-format-and-architecture). Routers call services; a dependency provider such as `api/v1/deps.py` wires services to repositories. Run `lint-imports` separately from pytest and check that new packages are covered by the contracts. The linter checks configured static import boundaries, not transaction ownership or runtime behavior.

### Request flows

- **Read:** Parse query and path values and resolve the caller's identity. Apply the access policy before returning data; for scoped data, carry the tenant or owner constraint into the query. Map the result to the public response schema while the required data is available. Bound list size and use a stable order with a unique tie-breaker for pagination.
- **Write:** Validate the request schema at the HTTP boundary and check business invariants in the use case. Keep dependent checks and writes atomic where correctness requires it; use storage constraints for invariants that must hold under concurrent requests. Return success only after the required write commits.
- **Errors:** Distinguish invalid input, missing data, business conflicts, and dependency failures. Translate expected failures to the existing HTTP contract at the boundary. For unexpected failures, log the cause internally with a request ID and return a generic error without exposing internals.

## Service conventions

```text
services/
├── <domain>/      <domain>_service.py
└── <technical>/   <technical>_service.py  # optional: cache, auth, ai, billing, etc.
```

Rules:

- Create only the service folders the project actually needs.
- Each service subfolder should expose its service from `__init__.py` when imports benefit from it.
- Technical services such as cache, auth, or AI are optional and should be injected, not constructed inside endpoints.
- Domain services should not call other domain services directly unless the project already has an orchestration pattern.
- Services should not contain raw SQL.

## Lifespan pattern

FastAPI recommends `lifespan` async context managers for app startup/shutdown resources.

```python
@asynccontextmanager
async def lifespan(app: FastAPI):
    yield

app = FastAPI(title=settings.PROJECT_NAME, lifespan=lifespan)
```

Use lifespan for app-wide resources such as DB engines, Redis clients, HTTP clients, model loading, or cleanup. Avoid heavy resource initialization at import time when it would slow tests.

### Resource scopes and dependency wiring

- **Application:** `create_app()` wires settings, routers and middleware. Create resources that need cleanup in lifespan; expose them through dependency providers rather than importing global clients into feature modules. Each worker process owns its resources: budget database connections per worker and do not treat in-memory data as shared or durable.
- **Request:** Resolve the caller, request context and session at the HTTP boundary. A dependency using `yield` should release what it acquired and let failures propagate. If a streaming response still needs a resource, keep it available for the stream or let the stream own it explicitly.
- **Job:** Pass IDs or immutable input to work that outlives a request. Acquire the job's own session and clients as needed; do not capture a request's session. Use durable job delivery only when the work must survive a restart.

### Startup, probes, and shutdown

1. **Start:** Validate required settings and initialize required resources with bounded waits. Fail startup with a safe diagnostic if initialization cannot complete. Run schema migrations separately from app startup when deploying multiple replicas.
2. **Probe:** Keep liveness independent of external dependencies. Add readiness when routing traffic depends on external systems; check only required dependencies and bound the entire check, including pool acquisition. Return `503` when not ready. The starter's `/health` is liveness, not a database check.
3. **Stop:** Coordinate draining with the server and deployment platform. Stop accepting new work, allow in-flight work a bounded time to finish, then close clients and pools. Leave enough time for process cleanup before the platform's termination deadline.

## Database pattern

SQLAlchemy documents that a single `AsyncSession` is not safe to share across concurrent tasks. Use one session per request/task.

See the starter's [app lifespan](../template/app/main.py) and [session dependency](../template/app/core/dependencies.py) for the wiring. The lifespan creates the engine and session factory, exposes the factory through app state, and disposes the engine on shutdown. The dependency opens and closes a session for the request; it does not own the transaction.

Rules:

- Keep `AsyncEngine` / `async_sessionmaker` app-wide.
- Keep `AsyncSession` request-scoped.
- Give one use-case boundary ownership of commit and rollback. The session provider manages session lifetime; repositories execute operations and can flush to obtain generated values, but they do not independently commit a multi-step write.
- Establish the transaction before the first participating query. For example, use `async with session.begin()` around the operation when the session is not already in a transaction. If an earlier dependency queried with that same session, resolve ownership explicitly rather than starting another transaction blindly.
- Map the data needed for the response before the session closes. Load required relationships explicitly and check list queries for N+1 access rather than relying on serialization to fetch data.
- Keep slow external calls out of open transactions where possible. If a committed change must trigger an external effect reliably, record the intent in the same transaction and deliver it separately with retry and deduplication. Do not assume a database rollback can undo a provider call.

### Schema migrations and rollout

For the bundled PostgreSQL starter, follow the [migration runbook](../template/migrations/README.md) for release gates, rolling upgrades, and recovery.

- When the project uses Alembic, ship schema changes with a migration. Review [autogenerated revisions](https://alembic.sqlalchemy.org/en/latest/autogenerate.html) as candidates: check renames, data backfills, nullability, constraints, and indexes manually.
- Apply migrations in a dedicated deployment step, not from every API worker. Test upgrade from the deployed schema as well as from an empty database; confirm that pre-existing data remains valid.
- If old and new app versions overlap, keep the schema compatible with both. Add new structures first, backfill and switch callers, then remove old structures once no deployed caller needs them. For destructive changes, document recovery or a forward fix before rollout.

## Response envelope

Use one consistent API response shape when the project wants envelopes:

```python
class BaseResponse(BaseModel, Generic[T]):
    success: bool = True
    data: T | None = None

class PaginationMeta(BaseModel):
    page: int
    limit: int
    total: int

class PaginatedResponse(BaseModel, Generic[T]):
    success: bool = True
    data: list[T]
    pagination: PaginationMeta

class ErrorDetail(BaseModel):
    code: str
    message: str

class ErrorResponse(BaseModel):
    success: bool = False
    error: ErrorDetail
```

Do not introduce envelopes into an existing API that already has a different stable contract unless requested.

## Error pattern

FastAPI supports `HTTPException` and custom exception handlers. For larger apps, centralize domain/application errors.

Keep application errors independent of HTTP. In the starter, the [item service](../template/app/services/items.py) raises `ItemNotFound`; the [HTTP exception handler](../template/app/exceptions/handlers.py) maps it to status `404` and the public error code `ITEM_NOT_FOUND`. Keep status codes and public response details in the handler.

## Config pattern

FastAPI's settings guide uses Pydantic Settings, environment variables, `@lru_cache`, and dependency overrides for tests. Pydantic Settings also supports nested settings via env delimiters.

```python
class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file='.env', env_nested_delimiter='__')

    PROJECT_NAME: str = 'API'
    DATABASE_URL: str | None = None

    # Add only when cache/queue is enabled.
    REDIS_URL: str | None = None

    # Add only when JWT auth is enabled.
    JWT_SECRET: str | None = None
    JWT_ALGORITHM: str = 'HS256'
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
```

Required settings should fail fast at startup. Optional technical settings become required only when that feature is enabled.

## Security and CORS

- Put password hashing, JWT helpers, and token verification in `core/security.py` only when auth exists.
- Put route auth dependencies such as `get_current_user` in `api/v1/deps.py`.
- Use FastAPI `Security` / OAuth2 scopes when route-level permissions need scopes.
- Configure CORS with explicit origins when cross-origin browser access is needed. CORS is not authentication or CSRF protection.
- The starter enables CORS and Trusted Host independently through allowlists. When both are enabled, the request order is `RequestLogging → TrustedHostMiddleware → CORSMiddleware → FastAPI`. Invalid hosts are rejected before preflight; allowed origins receive CORS headers on fallback `500` responses generated inside FastAPI. The outer logging layer covers both. See [starter middleware configuration](../template/README.md#http-middleware) for settings and edge responsibilities.

## Logging

Start with Python's standard `logging` module. The starter uses it to emit JSON Lines without an additional logging library. See the [production logging setup](../template/README.md#production-logging) for the launch command and event fields.

For request summaries, log method, matched route template (or a fixed placeholder), status, duration, and request ID. Do not substitute the raw URL, path, or query string for the route template. Correlate unexpected failures by request ID and keep credentials, headers containing secrets, and request bodies out of logs.

## Rate limiting

Rate limiting is optional at the folder level. Put it in `core/limiter.py` only when the project implements rate limiting in the FastAPI app.

For public, auth-sensitive, or expensive endpoints such as login, token refresh, password reset, OTP, signup, webhooks, uploads, and AI calls, require rate limiting somewhere: FastAPI, reverse proxy, API gateway, or edge provider.

SlowAPI supports FastAPI/Starlette rate limiting, but its docs call it alpha quality, so avoid making it the mandatory default implementation.

## Testing

FastAPI supports overriding dependencies in tests via `app.dependency_overrides`.

Organize tests by test level, then mirror only the application layers that need tests:

```text
app/
└── tests/
    ├── conftest.py
    ├── unit/
    │   ├── core/
    │   │   └── test_security.py
    │   ├── schemas/
    │   │   └── test_users.py
    │   └── services/
    │       └── users/
    │           └── test_users_service.py
    ├── integration/
    │   ├── api/
    │   │   └── v1/
    │   │       └── test_users.py
    │   ├── integrations/
    │   │   └── test_payment_client.py
    │   └── repositories/
    │       └── test_users_repository.py
    └── e2e/
        ├── conftest.py
        └── test_user_journey.py
```

- `unit/`: Tests one unit without HTTP, DB, cache, queues, or external providers. Service tests use fake repositories/clients.
- `integration/`: Tests layer boundaries. Endpoint tests are integration tests because they exercise routers, schemas, dependencies, and services. Repository tests use a test database/session.
- `e2e/`: Tests critical user journeys through a running app, either as a local process or in a test deployment, with isolated test dependencies.
- Keep shared fixtures and dependency overrides in `tests/conftest.py`; keep E2E-only fixtures in `tests/e2e/conftest.py`.
- Reset overrides after tests with `app.dependency_overrides = {}`.
- Exercise lifespan in integration tests when startup registers resources. Use isolated test settings and confirm one test cannot leak mutable app state into another.
- For a write, verify that the success response corresponds to persisted state and that a failed operation leaves no partial write. Test authorization with both allowed and disallowed identities. Verify migrations on a separate, disposable test database that uses the same engine as production. Never run migration tests against a production database. See the starter's [migration runbook](../template/migrations/README.md) for PostgreSQL test setup.

## Applying the pattern to a change

| Change | Start here | Verify |
| --- | --- | --- |
| Add or modify an endpoint | [Request flows](#request-flows) and [response envelope](#response-envelope). | Status, response shape, validation, and access policy. Preserve the existing contract unless the change explicitly revises it. |
| Add a database-backed use case | [Database pattern](#database-pattern) and [schema migrations and rollout](#schema-migrations-and-rollout). | Transaction owner, rollback, constraints, and schema compatibility. |
| Add an outbound provider or background job | [Dependency direction](#dependency-direction) and [resource scopes](#resource-scopes-and-dependency-wiring). | Explicit timeouts, safe failure mapping, and retry only when repeated execution is safe. |
| Deploy the service | [Startup, probes, and shutdown](#startup-probes-and-shutdown), [security and CORS](#security-and-cors), and [rate limiting](#rate-limiting). | Verify configuration and resource limits in the deployed environment; the local starter is not a production configuration. |

See the [bundled starter](../template/README.md) for a runnable example and the [review procedure](review.md) for read-only inspection.
