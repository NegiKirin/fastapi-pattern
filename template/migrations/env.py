import asyncio
import logging
from time import perf_counter

from alembic import context
from alembic.util.exc import CommandError, DatabaseNotAtHead
from pydantic import AliasChoices, Field, PostgresDsn, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import require_asyncpg
from app.models.items import Base

LOCK_NAMESPACE = 73192468
LOCK_RESOURCE = 1
logger = logging.getLogger('alembic.env')


class MigrationSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file='.env', extra='ignore', hide_input_in_errors=True)

    database_url: PostgresDsn = Field(
        repr=False, validation_alias=AliasChoices('MIGRATION_DATABASE_URL', 'DATABASE_URL')
    )
    migration_connect_timeout_seconds: int = Field(default=10, gt=0, le=300)
    migration_lock_timeout_ms: int = Field(default=5000, gt=0, le=3_600_000)
    migration_statement_timeout_ms: int = Field(default=300_000, gt=0, le=86_400_000)

    @field_validator('database_url')
    @classmethod
    def validate_database_url(cls, url: PostgresDsn) -> PostgresDsn:
        return require_asyncpg(url)


def migrate(connection: Connection) -> None:
    locked = connection.scalar(
        text('SELECT pg_catalog.pg_try_advisory_lock(:namespace, :resource)'),
        {'namespace': LOCK_NAMESPACE, 'resource': LOCK_RESOURCE},
    )
    if not locked:
        raise MigrationLockHeld('Migration advisory lock is already held; stop and check the active job')
    logger.info('Migration advisory lock acquired')
    # End SQLAlchemy autobegin; the session lock remains held across revision commits.
    connection.commit()
    context.configure(connection=connection, target_metadata=Base.metadata, transaction_per_migration=True)
    with context.begin_transaction():
        context.run_migrations()


async def migrate_online(settings: MigrationSettings) -> None:
    engine = create_async_engine(
        str(settings.database_url),
        poolclass=NullPool,
        hide_parameters=True,
        connect_args={
            'timeout': settings.migration_connect_timeout_seconds,
            'server_settings': {
                'application_name': 'alembic-migration',
                'lock_timeout': str(settings.migration_lock_timeout_ms),
                'statement_timeout': str(settings.migration_statement_timeout_ms),
            },
        },
    )
    try:
        async with engine.connect() as connection:
            await connection.run_sync(migrate)
    finally:
        await engine.dispose()


def run() -> None:
    if context.is_offline_mode():
        context.configure(
            dialect_name='postgresql', target_metadata=Base.metadata, literal_binds=True, transaction_per_migration=True
        )
        with context.begin_transaction():
            context.run_migrations()
        return

    try:
        settings = MigrationSettings()  # pyright: ignore[reportCallIssue]
    except ValidationError:
        raise CommandError('Invalid migration settings; see migrations/README.md') from None

    logging.basicConfig(level=logging.INFO)
    started = perf_counter()
    try:
        asyncio.run(migrate_online(settings))
    except (DatabaseNotAtHead, MigrationLockHeld):
        raise
    except Exception as error:
        sqlstate = getattr(error.orig, 'sqlstate', None) if isinstance(error, DBAPIError) else None
        detail = f', SQLSTATE {sqlstate}' if sqlstate and len(sqlstate) == 5 and sqlstate.isalnum() else ''
        raise CommandError(
            f'Migration failed ({type(error).__name__}{detail}); inspect database state before retrying'
        ) from None
    finally:
        logger.info('Migration command ended after %.2f seconds', perf_counter() - started)


class MigrationLockHeld(CommandError):
    pass


run()
