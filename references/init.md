# Initialize from the bundled starter

Keep `SKILL.md`, `references/`, `rules/`, `scripts/`, and `template/` together, including the template's dotfiles. Copying requires Node.js 22 and a filesystem that supports hard links; Git is used for default target discovery when available. Use a trusted shell (including its `PATH`) and directories only trusted processes can modify. The initializer checks for symlinks and stale files, but its path checks and writes are not atomic against concurrent filesystem changes.

## Preview and apply

Run from the caller's working directory, with an absolute `SKILL_DIR`. Supply a project name of up to 64 characters: lowercase ASCII, starting with a letter, with digits and single hyphens allowed. Names that match a dependency in the bundled lockfile are rejected. The initializer updates project metadata, the lockfile's project identity, and the app title. Imports remain under `app`.

```sh
node "$SKILL_DIR/scripts/init_project.mjs" --name billing-api --target './my app'
# After approval of the exact preview, substitute its actual plan ID.
node "$SKILL_DIR/scripts/init_project.mjs" --name billing-api --target './my app' --apply "$PLAN_ID"
```

Omit `--target` to use the caller's Git root or the current directory outside Git. Relative targets are resolved from the caller's working directory. Quote each value as a separate argument; prefix a relative target starting with `--` with `./`.

- `CREATE` adds a file; `UNCHANGED` leaves identical bytes untouched. `CONFLICT` blocks the whole apply. `OVERWRITE` requires an explicit `--overwrite` preview and approval listing every replacement. Pass the same name, target, and overwrite mode on apply. A changed plan needs fresh approval. `PLAN_ID` checks freshness, not authorization.
- Symlinks on inspected paths, file/directory collisions, protected paths, and targets inside the skill bundle block the operation. The script skips local Python environments and test artifacts in the starter. It does not scan unrelated destination files.
- `BACKUP` names a temporary directory outside the target. `BACKUP_COMPLETE` means every replacement's original bytes were saved before target writes. Keep that backup safe; it can contain private files and may be removed by the OS. If apply fails, compare `WRITING` and `WRITTEN` with the approved preview before retrying. Earlier writes are not rolled back automatically.
- After apply, repeat the preview with the same options: every entry should be `UNCHANGED`.

## Set up the new app manually

Follow the [starter README](../template/README.md) to install from the lockfile, run tests, and start the local API. Init does not install dependencies or rules, run copied code, or change Git settings. It does not verify runtime behavior. Provision PostgreSQL and apply the bundled migration during manual setup. Init is not an upgrade tool for an existing generated project or database.

## Install project rules separately (optional)

Copy or symlink `rules/fastapi-pattern/` to `.claude/rules/fastapi-pattern/` in the target project if it adopts the pattern. Preserve existing rules and resolve collisions manually. The skill's review uses its bundled rules regardless.
