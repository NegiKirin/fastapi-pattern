---
name: fastapi-pattern
description: Review a FastAPI service or initialize one from the bundled starter.
disable-model-invocation: true
argument-hint: 'review [--target PATH] | init --name NAME [--target PATH] [--overwrite]'
---

# FastAPI pattern

Parse `$ARGUMENTS` as `review` or `init` with the options above. Ask when the mode or target is unclear. Resolve relative targets from the caller's working directory; default to its Git root or the current directory outside Git. Pass values as literal arguments, never as shell source.

## `review`

Read the [review procedure](references/review.md) and [architecture rules](rules/fastapi-pattern/architecture.md). Report the target, traced flow, ranked findings, and unverified checks. Stop without writing to the target or running its code.

## `init`

1. **Preview.** Read the [init procedure](references/init.md). Ask for the project name if missing; do not infer it. Run `node "${CLAUDE_SKILL_DIR}/scripts/init_project.mjs" --name NAME` from the caller's directory, passing the name and optional target as separate quoted arguments. Include `--overwrite` only if explicitly requested. Omit `--apply`. Obtain an absolute destination, complete file actions, and a `PLAN_ID` or blocker.
2. **Confirm.** Show the exact destination and all file actions. List each replacement and explain the backup. Stop if blocked or no files will change. Otherwise wait for explicit approval of this exact preview; requesting init is not approval.
3. **Apply.** Add `--apply PLAN_ID` with the same name, target, and overwrite mode. If the plan changed, preview again and request fresh approval. Report completion or partial writes and any backup location. Inspect the destination before retrying after an I/O error.
4. **Hand off.** Point to [manual setup](references/init.md#set-up-the-new-app-manually) and [optional rule installation](references/init.md#install-project-rules-separately-optional). Init does not install dependencies or rules, build, or run the app.
