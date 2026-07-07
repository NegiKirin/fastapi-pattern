---
description: Use when building or reviewing FastAPI backends with routers, services, repositories, schemas, async SQLAlchemy, Alembic, optional technical services, integrations, and production-ready API conventions.
---

# FastAPI Pattern

Use this skill when the user asks to create, review, or refactor a FastAPI backend.

## Common stack

Use only what the project needs:

- Python 3.12+
- FastAPI
- Pydantic v2 / Pydantic Settings
- pytest, pytest-asyncio, httpx
- SQLAlchemy 2.0 async + Alembic + PostgreSQL, when the app uses a database
- Redis, Celery, JWT, S3, AI clients, rate limiting, only when the feature exists

## Architecture rule

```text
Router → Service → Repository → Database
       ↓
 Middleware + Dependencies
```

This structure is a menu, not a checklist. Keep endpoints thin, but do not create empty layers or optional folders before the project needs them.

## Before writing code

1. Check the existing project structure first.
2. Reuse existing dependencies and patterns.
3. Prefer the smallest working diff.
4. Add tests for new behavior when code is changed.
5. Keep security checks at trust boundaries: input validation, auth, secrets, CORS, and database access.
6. Use `lifespan` for app-wide resources such as DB engines, Redis, HTTP clients, or ML/AI clients.

## Must

- Validate request input with Pydantic schemas.
- Use `response_model` on endpoints.
- Use `Depends()` for dependencies and auth.
- Keep secrets in settings/environment, never source code.
- Use async I/O for database and external service calls.
- Raise domain/application errors consistently.
- If the project uses Alembic, add migrations for model changes.

## Never

- Never put raw SQL in router or service layers.
- Never instantiate shared technical services directly inside endpoints.
- Never let endpoints contain business workflows.
- Never swallow errors silently.
- Never add speculative abstractions.

## Reference files

Read these only when needed:

- `reference.md` — full project structure and layer conventions.
- `examples.md` — copyable FastAPI snippets.
