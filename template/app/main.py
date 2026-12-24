import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import cache
from typing import Literal

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ValidationError
from pydantic_settings import SettingsError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.types import ASGIApp, Receive, Scope, Send

from app.api.v1.router import router
from app.core.config import Settings
from app.exceptions.handlers import internal_error, item_not_found
from app.middleware.request_logging import RequestLogging
from app.services.items import ItemNotFound


class HealthResponse(BaseModel):
    status: Literal['ok', 'unavailable'] = 'ok'


def create_app(settings: Settings | None = None) -> FastAPI:
    @cache
    def load_settings() -> Settings:
        try:
            return settings if settings is not None else Settings()  # pyright: ignore[reportCallIssue]
        except (ValidationError, SettingsError):
            raise RuntimeError('Invalid app settings; see .env.example') from None

    class StarterFastAPI(FastAPI):
        def build_middleware_stack(self) -> ASGIApp:
            inner = super().build_middleware_stack()

            @cache
            def request_stack() -> RequestLogging:
                config = load_settings()
                app = inner
                # CORS must see FastAPI's fallback 500; host checks must run before preflight.
                if config.cors_origins:
                    app = CORSMiddleware(
                        app,
                        allow_origins=config.cors_origins,
                        allow_methods=('GET', 'POST'),
                        expose_headers=('X-Request-ID',),
                    )
                if config.trusted_hosts:
                    app = TrustedHostMiddleware(app, allowed_hosts=config.trusted_hosts, www_redirect=False)
                return RequestLogging(app)

            async def dispatch(scope: Scope, receive: Receive, send: Send) -> None:
                if scope['type'] == 'lifespan':
                    # Validate settings inside lifespan so Uvicorn sees a startup failure.
                    await inner(scope, receive, send)
                else:
                    await request_stack()(scope, receive, send)

            return dispatch

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        config = load_settings()
        engine = create_async_engine(str(config.database_url), hide_parameters=True)
        app.state.sessions = async_sessionmaker(engine)
        app.state.engine = engine
        app.state.readiness_timeout = config.readiness_timeout
        try:
            yield
        finally:
            await engine.dispose()

    app = StarterFastAPI(title='fastapi-example', lifespan=lifespan)
    app.include_router(router)
    app.add_exception_handler(ItemNotFound, item_not_found)
    app.add_exception_handler(Exception, internal_error)

    @app.get('/health', response_model=HealthResponse, tags=['health'])
    async def health() -> HealthResponse:
        return HealthResponse()

    @app.get('/ready', response_model=HealthResponse, tags=['health'], responses={503: {'model': HealthResponse}})
    async def ready() -> HealthResponse | JSONResponse:
        try:
            async with asyncio.timeout(app.state.readiness_timeout):
                async with app.state.engine.connect() as connection:
                    await connection.execute(text('SELECT 1'))
        except (SQLAlchemyError, OSError, TimeoutError):
            return JSONResponse(status_code=503, content=HealthResponse(status='unavailable').model_dump())
        return HealthResponse()

    return app


app = create_app()
