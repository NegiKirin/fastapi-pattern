import asyncio
import json
import logging

import pytest
from starlette.types import Message, Receive, Scope, Send

from app.core.logger import JsonFormatter, ReportedRequestErrorFilter
from app.middleware.request_logging import RequestLogging


@pytest.mark.parametrize('ending', ['complete', 'disconnect', 'error'])
def test_stream_summary_preserves_status_and_tracks_outcome(ending: str, caplog: pytest.LogCaptureFixture) -> None:
    async def application(scope: Scope, receive: Receive, send: Send) -> None:
        await send({'type': 'http.response.start', 'status': 200, 'headers': []})
        await send({'type': 'http.response.body', 'body': b'first', 'more_body': True})
        assert not caplog.records
        if ending == 'error':
            raise RuntimeError('private-exception-marker')
        if ending == 'disconnect':
            await receive()
        else:
            await send({'type': 'http.response.body', 'body': b'last'})

    async def receive() -> Message:
        return {'type': 'http.disconnect'}

    async def send(_message: Message) -> None:
        pass

    async def run() -> None:
        scope: Scope = {'type': 'http', 'method': 'GET', 'path': '/private-path-marker'}
        try:
            await RequestLogging(application)(scope, receive, send)
        except RuntimeError:
            server = logging.getLogger('uvicorn.error')
            duplicate_filter = ReportedRequestErrorFilter()
            server.addFilter(duplicate_filter)
            try:
                server.exception('simulated server report')
            finally:
                server.removeFilter(duplicate_filter)
            assert ending == 'error'

    with caplog.at_level(logging.INFO):
        asyncio.run(run())
    output = [JsonFormatter().format(record) for record in caplog.records]
    assert all(len(line.splitlines()) == 1 for line in output)
    assert not any('private-' in line for line in output)
    records = [json.loads(line) for line in output]
    assert [record['event'] for record in records] == (
        ['http.request.error', 'http.request.completed'] if ending == 'error' else ['http.request.completed']
    )
    summary = records[-1]
    assert summary['status_code'] == 200
    assert summary['outcome'] == {'complete': 'ok', 'disconnect': 'disconnect', 'error': 'error'}[ending]
    assert summary['route'] == '-'
    assert summary['duration_ms'] >= 0
    assert all(record['request_id'] == summary['request_id'] for record in records)
