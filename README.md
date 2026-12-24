# fastapi-pattern

A standalone Claude Code skill for reviewing FastAPI backends and initializing projects from a bundled starter.

## Install

From the parent directory of this repository:

```sh
mkdir -p ~/.claude/skills
ln -s "$PWD/fastapi-pattern" ~/.claude/skills/fastapi-pattern
```

For one project, copy or symlink the same bundle to `.claude/skills/fastapi-pattern/` in that project. Keep `SKILL.md`, `references/`, `rules/`, `scripts/`, and `template/` together, including dotfiles. Open a session in the project that will use the skill.

## Use

```text
/fastapi-pattern review
/fastapi-pattern review --target ../my-api
/fastapi-pattern init --name billing-api --target ./billing
```

- **Review** traces the service from source and reports evidence-backed findings without modifying files or running the app. See the [review procedure](references/review.md).
- **Init** previews file actions and requests approval before copying anything. Replacements require explicit `--overwrite` and are backed up before writes. The starter includes `/health`, PostgreSQL readiness at `/ready`, and an item create/read example backed by PostgreSQL and Alembic. See the [init procedure](references/init.md) and [starter setup](template/README.md).

Targets are relative to the caller's working directory. With no target, both modes default to the caller's Git root or the current directory outside Git.

For daily development, [install the architecture rules separately](references/init.md#install-project-rules-separately-optional). Use the [architecture reference](references/architecture.md) for design guidance and the [bundled starter](template/README.md) for a runnable example.

## Verify the bundle

From the repository root, run the initializer tests and the template architecture regression tests:

```sh
node --test scripts/tests/*.test.mjs
uv run --project template --locked pytest scripts/tests/test_architecture.py
```

To verify the starter itself, follow the commands in its README from a freshly initialized directory.

The initializer is adapted from [rust-web-service-pattern](https://github.com/NegiKirin/rust-web-service-pattern); see its [MIT notice](scripts/LICENSE.rust-web-service).
