from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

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


@app.middleware("http")
async def enforce_max_request_body_size(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    """Reject oversized request bodies before buffering them in memory."""
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            if int(content_length) > settings.max_request_body_bytes:
                return JSONResponse(
                    status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                    content={
                        "detail": "Request body exceeds maximum allowed size.",
                        "code": "PAYLOAD_TOO_LARGE",
                    },
                )
        except ValueError:
            pass
    return await call_next(request)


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
