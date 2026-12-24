from fastapi import Request
from fastapi.responses import JSONResponse

from app.core.constants import REQUEST_ID_HEADER
from app.schemas.items import ErrorDetail, ErrorResponse


async def internal_error(request: Request, _error: Exception) -> JSONResponse:
    request_id = getattr(request.state, 'request_id', None)
    headers = {REQUEST_ID_HEADER: request_id} if request_id else None
    return JSONResponse(status_code=500, content={'detail': 'Internal Server Error'}, headers=headers)


async def item_not_found(_request: Request, _error: Exception) -> JSONResponse:
    error = ErrorResponse(error=ErrorDetail(code='ITEM_NOT_FOUND', message='Item not found'))
    return JSONResponse(status_code=404, content=error.model_dump())
