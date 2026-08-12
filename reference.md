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
│   └── logging.py
├── db/                   # optional: only if DB is used
│   ├── base.py
│   └── session.py
├── tests/
└── migrations/           # optional: only if Alembic is used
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
- Raises application errors with stable codes.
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

## Database pattern

SQLAlchemy documents that a single `AsyncSession` is not safe to share across concurrent tasks. Use one session per request/task.

```python
engine = create_async_engine(settings.DATABASE_URL)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)

async def get_session() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session
```

Rules:

- Keep `AsyncEngine` / `async_sessionmaker` app-wide.
- Keep `AsyncSession` request-scoped.
- Let services coordinate multi-step transactions.
- Let repositories perform database operations with the injected session.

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

```python
class AppError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400):
        self.code = code
        self.message = message
        self.status_code = status_code
        super().__init__(message)
```

Raise stable error codes from services and map them to HTTP responses in `exceptions/handlers.py`.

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
- Configure CORS explicitly. FastAPI documents that wildcard origins/methods/headers cannot be used with `allow_credentials=True`; specify origins when credentials are enabled.

## Logging

Use Python stdlib `logging` first. Add `structlog` only when the project needs structured JSON logs.

Suggested files:

```text
core/logger.py
middleware/logging.py
```

Keep request logs useful: method, path, status code, duration, request ID, and error context. Do not log secrets or raw credentials.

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
- `e2e/`: Tests critical user journeys through a running app, using sandbox dependencies where needed. Do not create this directory until the project has a deployment or container stack to exercise.
- Keep shared fixtures and dependency overrides in `tests/conftest.py`; keep E2E-only fixtures in `tests/e2e/conftest.py`.
- Reset overrides after tests with `app.dependency_overrides = {}`.
