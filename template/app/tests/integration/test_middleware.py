import pytest
from fastapi.testclient import TestClient
from pydantic import PostgresDsn, ValidationError

from app.core.config import Settings
from app.main import create_app

ORIGIN = 'https://frontend.example'
HOST = 'api.example'
DSN = PostgresDsn('postgresql+asyncpg://127.0.0.1:1/unavailable')


def test_default_middleware_leaves_hosts_and_origins_unrestricted_by_policy() -> None:
    with TestClient(create_app(Settings(database_url=DSN)), base_url='http://other.example') as client:
        response = client.get('/health', headers={'Origin': ORIGIN})
    assert response.status_code == 200
    assert response.headers['x-request-id']
    assert 'access-control-allow-origin' not in response.headers


def test_enabled_middleware_checks_host_before_preflight_and_wraps_errors() -> None:
    app = create_app(Settings(database_url=DSN, cors_origins=(ORIGIN,), trusted_hosts=(HOST,)))

    @app.get('/unexpected-error')
    async def fail() -> None:
        raise RuntimeError('test-only internal error')

    with TestClient(app, base_url=f'https://{HOST}', raise_server_exceptions=False) as client:
        headers = {
            'Origin': ORIGIN,
            'Access-Control-Request-Method': 'POST',
            'Access-Control-Request-Headers': 'content-type',
        }
        preflight = client.options('/api/v1/items', headers=headers)
        bad_host = client.options('/api/v1/items', headers={**headers, 'Host': 'other.example'})
        bad_origin = client.options('/api/v1/items', headers={**headers, 'Origin': 'https://other.example'})
        failure = client.get('/unexpected-error', headers={'Origin': ORIGIN})

    assert preflight.status_code == 200
    assert preflight.headers['access-control-allow-origin'] == ORIGIN
    assert bad_host.status_code == bad_origin.status_code == 400
    assert 'access-control-allow-origin' not in bad_host.headers
    assert 'access-control-allow-origin' not in bad_origin.headers
    assert failure.status_code == 500
    assert failure.json() == {'detail': 'Internal Server Error'}
    assert failure.headers['access-control-allow-origin'] == ORIGIN
    assert failure.headers['access-control-expose-headers'] == 'X-Request-ID'
    assert all(response.headers['x-request-id'] for response in (preflight, bad_host, bad_origin, failure))


def test_environment_enables_policies_for_ordinary_requests(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('DATABASE_URL', str(DSN))
    monkeypatch.setenv('CORS_ORIGINS', f'["{ORIGIN}"]')
    monkeypatch.setenv('TRUSTED_HOSTS', f'["{HOST}"]')

    with TestClient(create_app(), base_url=f'https://{HOST}') as client:
        allowed = client.get('/health', headers={'Origin': ORIGIN})
        disallowed = client.get('/health', headers={'Origin': 'https://other.example'})
        same_origin = client.get('/health')
        bad_host = client.get('/health', headers={'Host': 'other.example'})

    assert allowed.status_code == disallowed.status_code == same_origin.status_code == 200
    assert allowed.headers['access-control-allow-origin'] == ORIGIN
    assert allowed.headers['vary'] == 'Origin'
    assert 'access-control-allow-credentials' not in allowed.headers
    assert bad_host.status_code == 400
    assert all(
        'access-control-allow-origin' not in response.headers for response in (disallowed, same_origin, bad_host)
    )


def test_malformed_allowlist_fails_startup_with_safe_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('DATABASE_URL', str(DSN))
    monkeypatch.setenv('CORS_ORIGINS', 'not-json')
    app = create_app()

    with pytest.raises(RuntimeError, match=r'^Invalid app settings; see \.env\.example$'), TestClient(app):
        pytest.fail('Invalid configuration must fail startup')


@pytest.mark.parametrize(
    ('name', 'value'),
    [
        ('CORS_ORIGINS', '["*"]'),
        ('CORS_ORIGINS', '["https://frontend.example/path"]'),
        ('CORS_ORIGINS', '["https://frontend.example:65536"]'),
        ('TRUSTED_HOSTS', '["*.example"]'),
        ('TRUSTED_HOSTS', '["api.example:443"]'),
    ],
)
def test_invalid_allowlist_fails_configuration(name: str, value: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError):
        Settings(database_url=DSN)
