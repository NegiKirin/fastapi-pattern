import json
import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import PostgresDsn

from app.core.config import Settings
from app.core.logger import JsonFormatter
from app.main import create_app


def test_liveness_and_readiness_when_database_is_unavailable() -> None:
    settings = Settings(database_url=PostgresDsn('postgresql+asyncpg://127.0.0.1:1/unavailable'), readiness_timeout=0.2)
    with TestClient(create_app(settings)) as client:
        health = client.get('/health')
        ready = client.get('/ready')

    assert health.json() == {'status': 'ok'}
    assert health.headers['x-request-id']
    assert ready.status_code == 503
    assert ready.json() == {'status': 'unavailable'}


def test_blank_name_returns_validation_error() -> None:
    settings = Settings(database_url=PostgresDsn('postgresql+asyncpg://127.0.0.1:1/unavailable'))
    with TestClient(create_app(settings)) as client:
        response = client.post('/api/v1/items', json={'name': '  '})
    assert response.status_code == 422


def test_request_log_uses_route_template_and_matches_response_id(caplog: pytest.LogCaptureFixture) -> None:
    settings = Settings(database_url=PostgresDsn('postgresql+asyncpg://127.0.0.1:1/unavailable'))
    with TestClient(create_app(settings), raise_server_exceptions=False) as client:
        with caplog.at_level('INFO', logger='app.http'):
            rejected = client.get('/api/v1/items/not-a-uuid?token=query-marker')
            failed = client.post('/api/v1/items', json={'name': 'body-marker'})

    assert rejected.status_code == 422
    assert failed.status_code == 500
    assert failed.json() == {'detail': 'Internal Server Error'}
    records = [JsonFormatter().format(record) for record in caplog.records if record.name == 'app.http']
    events = [json.loads(record) for record in records]
    summaries = [event for event in events if event['event'] == 'http.request.completed']
    assert len(summaries) == 2
    assert summaries[0]['route'] == '/items/{item_id}'
    assert summaries[1]['route'] == '/items'
    assert [event['status_code'] for event in summaries] == [422, 500]
    assert [event['request_id'] for event in summaries] == [
        rejected.headers['x-request-id'],
        failed.headers['x-request-id'],
    ]
    assert summaries[0]['request_id'] != summaries[1]['request_id']
    assert [event['request_id'] for event in events if event['event'] == 'http.request.error'] == [
        failed.headers['x-request-id']
    ]
    assert all(marker not in ''.join(records) for marker in ('not-a-uuid', 'query-marker', 'body-marker'))


def test_items_persist_across_app_instances() -> None:
    url = os.getenv('TEST_DATABASE_URL')
    if not url:
        pytest.skip('Set TEST_DATABASE_URL to a dedicated PostgreSQL test database migrated to head')
    settings = Settings(database_url=PostgresDsn(url))
    with TestClient(create_app(settings)) as client:
        assert client.get('/ready').status_code == 200
        created = client.post('/api/v1/items', json={'name': 'Notebook'})
        assert created.status_code == 201
        item_id = created.json()['data']['id']

    with TestClient(create_app(settings)) as client:
        fetched = client.get(f'/api/v1/items/{item_id}')
        missing = client.get(f'/api/v1/items/{uuid4()}')

    assert fetched.status_code == 200
    assert fetched.json() == {'success': True, 'data': {'id': item_id, 'name': 'Notebook'}}
    assert missing.status_code == 404
    assert missing.json() == {'success': False, 'error': {'code': 'ITEM_NOT_FOUND', 'message': 'Item not found'}}
