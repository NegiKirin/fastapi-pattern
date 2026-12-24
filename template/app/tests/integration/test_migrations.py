import asyncio
import os
import shutil
import subprocess
import sys
from collections.abc import AsyncGenerator, Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

import asyncpg
import pytest
from fastapi.testclient import TestClient
from pydantic import PostgresDsn
from sqlalchemy.engine import make_url

from app.core.config import Settings
from app.main import create_app

ROOT = Path(__file__).resolve().parents[3]


@asynccontextmanager
async def connect(url: str) -> AsyncGenerator[asyncpg.Connection]:
    conn = await asyncpg.connect(url.replace('postgresql+asyncpg://', 'postgresql://', 1), timeout=5)
    try:
        yield conn
    finally:
        await conn.close(timeout=5)


@pytest.fixture
def database() -> Iterator[str]:
    dsn = os.getenv('MIGRATION_TEST_ADMIN_URL')
    if not dsn:
        pytest.skip('Set MIGRATION_TEST_ADMIN_URL to a maintenance DB on disposable PostgreSQL')
    admin = make_url(dsn)
    if admin.drivername != 'postgresql+asyncpg' or admin.database != 'postgres':
        pytest.fail('MIGRATION_TEST_ADMIN_URL must use postgresql+asyncpg and the postgres maintenance database')
    name = f'migration_test_{uuid4().hex}'

    async def execute(sql: str) -> None:
        async with connect(admin.render_as_string(hide_password=False)) as conn:
            await conn.execute(sql)

    asyncio.run(execute(f'CREATE DATABASE "{name}"'))
    try:
        yield admin.set(database=name).render_as_string(hide_password=False)
    finally:
        asyncio.run(execute(f'DROP DATABASE "{name}"'))


def alembic(root: Path, url: str, *args: str) -> subprocess.CompletedProcess[str]:
    env = {key: value for key, value in os.environ.items() if not key.startswith('MIGRATION_')}
    env.update(MIGRATION_DATABASE_URL=url, DATABASE_URL='not-used', MIGRATION_LOCK_TIMEOUT_MS='200')
    return subprocess.run(
        [sys.executable, '-m', 'alembic', *args],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )


def success(root: Path, url: str, *args: str) -> None:
    result = alembic(root, url, *args)
    if result.returncode != 0:
        pytest.fail(f'Alembic {args[0]} exited with status {result.returncode}')


def test_offline_sql_needs_no_valid_database_url() -> None:
    result = alembic(ROOT, 'not-a-database-url', 'upgrade', 'base:0001', '--sql')
    assert result.returncode == 0, result.stderr
    assert 'CREATE TABLE items' in result.stdout
    assert 'pg_try_advisory_lock' not in result.stdout


def test_bootstrap_and_head_gate(database: str) -> None:
    behind = alembic(ROOT, database, 'current', '--check-heads')
    assert behind.returncode != 0
    assert 'Database is not on all head revisions' in behind.stdout + behind.stderr
    success(ROOT, database, 'upgrade', '0001')
    success(ROOT, database, 'current', '--check-heads')
    success(ROOT, database, 'check')

    async def introduce_drift() -> None:
        async with connect(database) as conn:
            await conn.execute('ALTER TABLE items ALTER COLUMN name DROP NOT NULL')

    asyncio.run(introduce_drift())
    drift = alembic(ROOT, database, 'check')
    assert drift.returncode != 0
    assert 'New upgrade operations detected' in drift.stdout + drift.stderr


def test_connection_failure_does_not_print_credentials(database: str) -> None:
    wrong_password = uuid4().hex
    url = make_url(database).set(username=f'missing_{uuid4().hex}', password=wrong_password)
    dsn = url.render_as_string(hide_password=False)
    rejected = alembic(ROOT, dsn, 'current')
    output = rejected.stdout + rejected.stderr
    assert rejected.returncode != 0
    assert 'Migration failed' in output
    if wrong_password in output or dsn in output:
        pytest.fail('Alembic exposed credentials in a connection error')


def test_populated_upgrade_under_contention(database: str, tmp_path: Path) -> None:
    shutil.copytree(ROOT / 'migrations', tmp_path / 'migrations', ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copyfile(ROOT / 'alembic.ini', tmp_path / 'alembic.ini')
    shutil.copytree(ROOT / 'app', tmp_path / 'app', ignore=shutil.ignore_patterns('__pycache__', 'tests'))
    (tmp_path / 'migrations/versions/0002_expand.py').write_text(
        'from alembic import op\n'
        "revision = '0002'\ndown_revision = '0001'\n"
        "def upgrade():\n    op.execute('ALTER TABLE items ADD COLUMN display_name varchar(120)')\n",
        encoding='utf-8',
    )
    (tmp_path / 'migrations/versions/0003_check_lock.py').write_text(
        """from alembic import op
from sqlalchemy import text

revision = '0003'
down_revision = '0002'


def upgrade():
    conn = op.get_bind()
    committed = conn.scalar(text(
        "SELECT xmin <> pg_current_xact_id()::xid FROM alembic_version WHERE version_num = '0002'"
    ))
    held = conn.scalar(text(
        "SELECT EXISTS (SELECT FROM pg_locks WHERE locktype = 'advisory' "
        "AND pid = pg_backend_pid() AND granted AND classid = 73192468 "
        "AND objid = 1 AND objsubid = 2)"
    ))
    if not (committed and held):
        raise RuntimeError('Expected a committed prior revision and a held session lock')
""",
        encoding='utf-8',
    )
    success(tmp_path, database, 'upgrade', '0001')
    with TestClient(create_app(Settings(database_url=PostgresDsn(database)))) as client:
        first = client.post('/api/v1/items', json={'name': 'before expand'})
        assert first.status_code == 201
        asyncio.run(rehearse_upgrade(tmp_path, database, client))
        assert client.get(f'/api/v1/items/{first.json()["data"]["id"]}').json() == first.json()


async def rehearse_upgrade(root: Path, url: str, old_client: TestClient) -> None:
    async with connect(url) as conn:
        await conn.execute('SELECT pg_advisory_lock(73192468, 1)')
        rejected = await asyncio.to_thread(alembic, root, url, 'upgrade', '0002')
        assert rejected.returncode != 0 and 'advisory lock is already held' in rejected.stdout + rejected.stderr
        assert url not in rejected.stdout + rejected.stderr
        await conn.execute('SELECT pg_advisory_unlock(73192468, 1)')
        async with conn.transaction():
            await conn.execute('LOCK TABLE items IN ACCESS SHARE MODE')
            blocked = await asyncio.to_thread(alembic, root, url, 'upgrade', '0002')
            assert blocked.returncode != 0 and '55P03' in blocked.stdout + blocked.stderr
            assert await conn.fetchval('SELECT version_num FROM alembic_version') == '0001'
        await asyncio.to_thread(success, root, url, 'upgrade', '0003')
        assert await conn.fetchval('SELECT version_num FROM alembic_version') == '0003'
        overlap = old_client.post('/api/v1/items', json={'name': 'overlap'})
        assert overlap.status_code == 201
        assert old_client.get(f'/api/v1/items/{overlap.json()["data"]["id"]}').json() == overlap.json()
        values = await conn.fetch('SELECT coalesce(display_name, name) AS label FROM items ORDER BY name')
        assert [row['label'] for row in values] == ['before expand', 'overlap']
        backfill = (
            'UPDATE items SET display_name = name WHERE id IN '
            '(SELECT id FROM items WHERE display_name IS NULL ORDER BY id LIMIT 10)'
        )
        assert await conn.execute(backfill) == 'UPDATE 2'
        assert old_client.post('/api/v1/items', json={'name': 'late old write'}).status_code == 201
        assert await conn.execute(backfill) == 'UPDATE 1'
        assert await conn.execute(backfill) == 'UPDATE 0'
        rows = await conn.fetch('SELECT name, display_name FROM items ORDER BY name')
        assert [(r['name'], r['display_name']) for r in rows] == [
            (v, v) for v in ('before expand', 'late old write', 'overlap')
        ]
