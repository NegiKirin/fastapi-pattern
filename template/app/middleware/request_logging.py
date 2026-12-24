from asyncio import CancelledError
from time import perf_counter
from uuid import uuid4

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.constants import REQUEST_ID_HEADER
from app.core.logger import report_request_error, request_id_context, request_logger


class RequestLogging:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope['type'] != 'http':
            await self.app(scope, receive, send)
            return

        request_id = uuid4().hex
        scope.setdefault('state', {})['request_id'] = request_id
        token = request_id_context.set(request_id)
        started = perf_counter()
        finished = None
        status = None
        outcome = None
        disconnected = False

        async def observe_receive() -> Message:
            nonlocal disconnected
            message = await receive()
            disconnected |= message['type'] == 'http.disconnect'
            return message

        async def observe_send(message: Message) -> None:
            nonlocal status, finished
            if message['type'] == 'http.response.start':
                message = {**message, 'headers': list(message.get('headers', []))}
                MutableHeaders(scope=message)[REQUEST_ID_HEADER] = request_id
            await send(message)
            if message['type'] == 'http.response.start':
                status = message['status']
            elif message['type'] == 'http.response.body' and not message.get('more_body', False):
                finished = perf_counter()

        try:
            await self.app(scope, observe_receive, observe_send)
        except CancelledError:
            outcome = 'disconnect' if disconnected else 'cancelled'
            raise
        except Exception as error:
            outcome = 'error'
            report_request_error(error)
            raise
        finally:
            try:
                request_logger.info(
                    'http.request.completed',
                    extra={
                        'http_request_id': request_id,
                        'method': scope['method'],
                        'route': getattr(scope.get('route'), 'path', '-'),
                        'status_code': status,
                        'duration_ms': round(((finished or perf_counter()) - started) * 1000, 3),
                        'outcome': outcome
                        or ('ok' if finished is not None else 'disconnect' if disconnected else 'incomplete'),
                    },
                )
            finally:
                request_id_context.reset(token)
