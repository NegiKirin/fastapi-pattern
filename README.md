# fastapi-pattern

Claude Code standalone skill for building and reviewing FastAPI backends.

## Command

```text
/fastapi-pattern
```

Claude Code derives this command from the installed folder name: `fastapi-pattern`.

## Install globally

From the parent directory of this repo:

```bash
ln -s "$PWD/fastapi-pattern" ~/.claude/skills/fastapi-pattern
```

Or use an absolute path:

```bash
ln -s /path/to/fastapi-pattern ~/.claude/skills/fastapi-pattern
```

Then restart Claude Code or run:

```text
/reload
```

## Install in one project

Copy or symlink this folder into the target project:

```text
.claude/skills/fastapi-pattern/
```

Expected layout:

```text
.claude/skills/fastapi-pattern/
├── SKILL.md
├── README.md
├── reference.md
└── examples.md
```

## What it provides

- FastAPI router/service/repository structure
- Pydantic v2 schema conventions
- SQLAlchemy 2.0 async repository pattern
- Alembic migration expectations
- Optional technical service and integration placement
- Response envelope and error handling patterns
- Testing guidance for API endpoints and services
