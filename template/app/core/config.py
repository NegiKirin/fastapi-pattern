import re

from pydantic import AnyHttpUrl, Field, PostgresDsn, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_HOST_LABEL = re.compile(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?')


def require_asyncpg(url: PostgresDsn) -> PostgresDsn:
    if url.scheme != 'postgresql+asyncpg' or len(url.hosts()) != 1:
        raise ValueError('Use a single-host postgresql+asyncpg URL')
    return url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file='.env', hide_input_in_errors=True)

    database_url: PostgresDsn = Field(repr=False)
    readiness_timeout: float = Field(default=1.0, gt=0, le=10)
    cors_origins: tuple[str, ...] = ()
    trusted_hosts: tuple[str, ...] = ()

    @field_validator('cors_origins')
    @classmethod
    def validate_cors_origins(cls, origins: tuple[str, ...]) -> tuple[str, ...]:
        for origin in origins:
            url = AnyHttpUrl(origin)
            if str(url) != f'{origin}/' or url.path != '/' or url.username is not None or url.password is not None:
                raise ValueError('Use an exact HTTP(S) origin without a path, credentials, query or fragment')
            if not url.host or '*' in url.host:
                raise ValueError('Use an explicit origin hostname')
        return origins

    @field_validator('trusted_hosts')
    @classmethod
    def validate_trusted_hosts(cls, hosts: tuple[str, ...]) -> tuple[str, ...]:
        for host in hosts:
            if len(host) > 253 or not all(_HOST_LABEL.fullmatch(label) for label in host.split('.')):
                raise ValueError('Use a lowercase hostname or IPv4 address without a wildcard or port')
        return hosts

    @field_validator('database_url')
    @classmethod
    def validate_database_url(cls, url: PostgresDsn) -> PostgresDsn:
        return require_asyncpg(url)
