from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .api.dependencies import close_http_client, create_http_client, set_http_client
from .api.exception_handlers import register_exception_handlers
from .api.routes import api_router
from .core.config import get_settings
from .core.logging import configure_logging
from .database.session import check_database, engine

settings = get_settings()

configure_logging()


@asynccontextmanager
async def lifespan(
    app: FastAPI,
) -> AsyncGenerator[None]:
    """
    Manage application startup and shutdown resources.
    """
    await check_database()
    client = create_http_client()
    app.state.http_client = client
    set_http_client(client)

    try:
        yield
    finally:
        await close_http_client()
        await engine.dispose()


app = FastAPI(
    title=settings.app_name,
    description="AI-powered codebase intelligence platform",
    version="0.1.0",
    lifespan=lifespan,
)

register_exception_handlers(app)

_cors_origins: list[str] = [settings.frontend_origin]
if settings.environment != "production":
    for _local_origin in ("http://localhost:3000", "http://127.0.0.1:3000"):
        if _local_origin not in _cors_origins:
            _cors_origins.append(_local_origin)


class _RequestBodyTooLargeError(Exception):
    """Raised when a streaming/chunked request exceeds max_request_body_bytes."""


class MaxRequestBodySizeMiddleware:
    """Pure ASGI middleware enforcing max request body size with or without Content-Length."""

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        for header_name, header_val in scope.get("headers", []):
            if header_name.lower() == b"content-length":
                try:
                    if int(header_val.decode("ascii")) > self.max_bytes:
                        response = JSONResponse(
                            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                            content={
                                "detail": "Request body exceeds maximum allowed size.",
                                "code": "PAYLOAD_TOO_LARGE",
                            },
                        )
                        await response(scope, receive, send)
                        return
                except (ValueError, UnicodeDecodeError):
                    pass

        received_bytes = 0
        too_large = False

        async def _bounded_receive() -> Message:
            nonlocal received_bytes, too_large
            message = await receive()
            if message["type"] == "http.request":
                body = message.get("body", b"")
                received_bytes += len(body)
                if received_bytes > self.max_bytes:
                    too_large = True
                    raise _RequestBodyTooLargeError()
            return message

        async def _guarded_send(message: Message) -> None:
            if too_large:
                return
            await send(message)

        with suppress(_RequestBodyTooLargeError):
            await self.app(scope, _bounded_receive, _guarded_send)

        if too_large:
            response = JSONResponse(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                content={
                    "detail": "Request body exceeds maximum allowed size.",
                    "code": "PAYLOAD_TOO_LARGE",
                },
            )
            await response(scope, receive, send)


app.add_middleware(MaxRequestBodySizeMiddleware, max_bytes=settings.max_request_body_bytes)


app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get(
    "/",
    tags=["Root"],
)
async def home() -> dict[str, str]:
    """Return basic API information."""
    return {
        "service": "CodeAtlas API",
        "message": "API is live and ready to serve requests",
        "status": "operational",
    }


@app.get(
    "/health",
    tags=["Health"],
)
async def health_check() -> dict[str, str]:
    """Return the application's liveness status."""
    return {
        "status": "healthy",
    }


@app.get(
    "/health/ready",
    tags=["Health"],
)
async def readiness() -> dict[str, str]:
    """Check whether the application is ready to serve requests."""
    get_settings()
    await check_database()

    return {
        "status": "ready",
    }


app.include_router(
    api_router,
    prefix="/api/v1",
)
