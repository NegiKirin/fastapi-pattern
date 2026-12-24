import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

const script = fileURLToPath(new URL('../init_project.mjs', import.meta.url));

function setup(t) {
  const root = mkdtempSync(join(tmpdir(), 'fastapi-init-test-'));
  t.after(() => import('node:fs/promises').then(({ rm }) => rm(root, { recursive: true, force: true })));
  const target = join(root, 'my app');
  const run = (...args) => spawnSync(process.execPath, [script, '--name', 'billing-api', '--target', target, ...args], {
    encoding: 'utf8', env: { ...process.env, TMPDIR: root },
  });
  return { target, run };
}

function plan(result) {
  assert.equal(result.status, 0, result.stderr);
  const id = result.stdout.match(/^PLAN_ID (\S+)$/m)?.[1];
  assert.ok(id, result.stdout);
  return id;
}

test('preview is read-only, apply renders identity, and a new preview is unchanged', (t) => {
  const { target, run } = setup(t);
  const id = plan(run());
  assert.equal(existsSync(target), false);
  const applied = run('--apply', id);
  assert.equal(applied.status, 0, applied.stderr);
  for (const file of ['pyproject.toml', 'uv.lock']) {
    assert.match(readFileSync(join(target, file), 'utf8'), /name = "billing-api"/);
  }
  assert.match(readFileSync(join(target, 'app/main.py'), 'utf8'), /title='billing-api'/);
  for (const file of [
    '.env.example',
    'alembic.ini',
    'logging.json',
    'app/core/config.py',
    'app/core/dependencies.py',
    'app/core/constants.py',
    'app/core/logger.py',
    'app/tests/integration/test_migrations.py',
    'migrations/README.md',
    'migrations/env.py',
    'migrations/script.py.mako',
    'migrations/versions/0001_create_items.py',
  ]) {
    assert.ok(existsSync(join(target, file)), file);
  }
  assert.equal(existsSync(join(target, '.env')), false);
  const preview = run();
  plan(preview);
  assert.match(preview.stdout, /^UNCHANGED "\.gitignore"$/m);
  assert.doesNotMatch(preview.stdout, /^(CREATE|OVERWRITE|CONFLICT) /m);
});

test('stale plans and conflicts write nothing; approved overwrite backs up the original', (t) => {
  const { target, run } = setup(t);
  const stale = plan(run());
  mkdirSync(target);
  writeFileSync(join(target, 'README.md'), 'original\n');
  assert.match(run('--apply', stale).stderr, /Stale or invalid plan ID/);
  assert.match(run('--apply', plan(run())).stderr, /Conflicts block apply/);
  assert.equal(existsSync(join(target, 'app')), false);
  const applied = run('--overwrite', '--apply', plan(run('--overwrite')));
  assert.equal(applied.status, 0, applied.stderr);
  const backup = JSON.parse(applied.stdout.match(/^BACKUP (.+)$/m)[1]);
  assert.equal(readFileSync(join(backup, 'README.md'), 'utf8'), 'original\n');
  assert.ok(applied.stdout.indexOf('BACKUP_COMPLETE') < applied.stdout.indexOf('WRITING'));
});

test('a symlink at a destination blocks preview even with overwrite', (t) => {
  const { target, run } = setup(t);
  mkdirSync(target);
  symlinkSync('missing', join(target, 'README.md'));
  const result = run('--overwrite');
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /Symlink is not allowed/);
});
