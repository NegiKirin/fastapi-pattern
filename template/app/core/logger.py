import json
import logging
import os
from contextvars import ContextVar
from datetime import UTC, datetime
from traceback import walk_tb
from types import TracebackType

request_id_context: ContextVar[str | None] = ContextVar('request_id', default=None)
request_logger = logging.getLogger('app.http')
_REPORTED = object()


def error_frames(traceback: TracebackType | None) -> list[dict[str, str | int]]:
    return [
        {'module': frame.f_globals.get('__name__', ''), 'function': frame.f_code.co_name, 'line': line}
        for frame, line in walk_tb(traceback)
    ]


def report_request_error(error: Exception) -> None:
    if request_logger.isEnabledFor(logging.ERROR):
        request_logger.error(
            'http.request.error',
            extra={
                'http_request_id': request_id_context.get(),
                'error_type': type(error).__name__,
                'frames': error_frames(error.__traceback__),
            },
        )
        error.__dict__['_starter_reported_request_error'] = _REPORTED


class ReportedRequestErrorFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        error = record.exc_info[1] if record.exc_info else None
        return error is None or error.__dict__.get('_starter_reported_request_error') is not _REPORTED


class JsonFormatter(logging.Formatter):
    def __init__(self) -> None:
        super().__init__()
        self.service = os.getenv('LOG_SERVICE_NAME', 'fastapi')

    def format(self, record: logging.LogRecord) -> str:
        fields: dict[str, object] = {
            'timestamp': datetime.fromtimestamp(record.created, UTC).isoformat(),
            'level': record.levelname,
            'logger': record.name,
            'service': self.service,
            'pid': record.process,
            'event': 'log.message',
        }
        if record.exc_info and (error := record.exc_info[1]) is not None:
            fields.update(error_type=type(error).__name__, frames=error_frames(record.exc_info[2]))
        if record.name == request_logger.name:
            fields['event'] = record.msg
            for key in ('method', 'route', 'status_code', 'duration_ms', 'outcome', 'error_type', 'frames'):
                if key in record.__dict__:
                    fields[key] = record.__dict__[key]
        elif not record.exc_info:
            fields['message'] = record.getMessage()
        if request_id := record.__dict__.get('http_request_id') or request_id_context.get():
            fields['request_id'] = request_id
        return json.dumps(fields, ensure_ascii=True)
