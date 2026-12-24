---
paths:
  - "**/*.py"
---

# FastAPI architecture rules

- **Composition:** Wire routers and shared dependencies in app construction. Manage resources that require startup and cleanup through lifespan. Keep configuration typed and secrets out of code, responses, and logs.
- **HTTP boundary:** Keep routers responsible for request validation, dependency injection, status codes, and response mapping. Use distinct request and response schemas. Preserve the existing API contract, including response and error shapes, unless a change is requested.
- **Business logic:** Put workflows in services when separation helps. Inject persistence and technical dependencies; keep SQL and transport-specific behavior out of services. Add layers to solve a demonstrated need, not to match the starter's file tree.
- **Persistence:** Keep storage queries in repositories when that boundary exists. Inject request-scoped sessions, bound multi-step transactions, and keep request-shared clients separate from sessions. Use nonblocking clients in async request paths. Include migrations with schema changes when the project uses Alembic.
- **Production boundaries:** Verify authorization on protected operations and abuse controls for sensitive or costly routes. Where CORS and host validation are enabled, reject untrusted hosts before preflight and preserve CORS headers on application error responses for allowed origins. Log route templates rather than raw URLs, and keep secrets out of request logs.
- **Verification:** Test behavior at the owning boundary, including validation, error paths, and the HTTP contract. Use dependency overrides or injected fakes where they isolate external resources, and reset overrides after each test.
