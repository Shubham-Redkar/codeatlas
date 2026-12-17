import logging

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from ..core.exceptions import (
    CodeAtlasError,
    GitCloneError,
    RepositoryLimitError,
    UpstreamConnectionError,
    UpstreamResponseError,
    UpstreamServiceError,
    UpstreamTimeoutError,
)
from ..database.repositories.usage_quota import (
    QuotaAccountingUnavailableError,
    QuotaExceededError,
)

logger = logging.getLogger(__name__)


def register_exception_handlers(app: FastAPI) -> None:
    """Register application-wide exception handlers."""

    @app.exception_handler(UpstreamConnectionError)
    async def upstream_connection_error_handler(
        request: Request,
        exc: UpstreamConnectionError,
    ) -> JSONResponse:
        logger.warning(
            "Upstream service connection failed: method=%s path=%s error=%s detail=%s",
            request.method,
            request.url.path,
            type(exc).__name__,
            exc,
        )

        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "detail": "The AI reasoning service is currently unavailable.",
                "code": "SERVICE_UNAVAILABLE",
            },
        )

    @app.exception_handler(UpstreamTimeoutError)
    async def upstream_timeout_error_handler(
        request: Request,
        exc: UpstreamTimeoutError,
    ) -> JSONResponse:
        logger.warning(
            "Upstream service timed out: method=%s path=%s error=%s detail=%s",
            request.method,
            request.url.path,
            type(exc).__name__,
            exc,
        )

        return JSONResponse(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            content={
                "detail": "The AI reasoning service timed out while processing the request.",
                "code": "GATEWAY_TIMEOUT",
            },
        )

    @app.exception_handler(UpstreamResponseError)
    async def upstream_response_error_handler(
        request: Request,
        exc: UpstreamResponseError,
    ) -> JSONResponse:
        logger.warning(
            "Upstream service response error: method=%s path=%s error=%s detail=%s",
            request.method,
            request.url.path,
            type(exc).__name__,
            exc,
        )

        return JSONResponse(
            status_code=status.HTTP_502_BAD_GATEWAY,
            content={
                "detail": "The AI reasoning service returned an invalid or unexpected response.",
                "code": "BAD_GATEWAY",
            },
        )

    @app.exception_handler(UpstreamServiceError)
    async def upstream_service_error_handler(
        request: Request,
        exc: UpstreamServiceError,
    ) -> JSONResponse:
        logger.warning(
            "Upstream service error: method=%s path=%s error=%s detail=%s",
            request.method,
            request.url.path,
            type(exc).__name__,
            exc,
        )

        return JSONResponse(
            status_code=status.HTTP_502_BAD_GATEWAY,
            content={
                "detail": "The AI reasoning service returned an invalid or unexpected response.",
                "code": "BAD_GATEWAY",
            },
        )

    @app.exception_handler(GitCloneError)
    async def git_clone_error_handler(
        request: Request,
        exc: GitCloneError,
    ) -> JSONResponse:
        logger.warning(
            "Git clone failed: method=%s path=%s",
            request.method,
            request.url.path,
        )

        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={
                "detail": "Failed to clone repository.",
                "code": "GIT_CLONE_ERROR",
            },
        )

    @app.exception_handler(RepositoryLimitError)
    async def repository_limit_error_handler(
        request: Request,
        exc: RepositoryLimitError,
    ) -> JSONResponse:
        logger.warning(
            "Repository limit exceeded: method=%s path=%s code=%s detail=%s",
            request.method,
            request.url.path,
            exc.code,
            exc,
        )

        return JSONResponse(
            status_code=exc.status_code,
            content={
                "detail": str(exc),
                "code": exc.code,
            },
        )

    @app.exception_handler(QuotaExceededError)
    async def quota_exceeded_error_handler(
        request: Request,
        exc: QuotaExceededError,
    ) -> JSONResponse:
        logger.warning(
            "Quota exceeded: method=%s path=%s metric=%s retry_after=%ds",
            request.method,
            request.url.path,
            exc.metric,
            exc.retry_after_seconds,
        )
        return JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            headers={"Retry-After": str(exc.retry_after_seconds)},
            content={
                "detail": str(exc),
                "code": exc.code,
                "metric": exc.metric,
                "retry_after_seconds": exc.retry_after_seconds,
            },
        )

    @app.exception_handler(QuotaAccountingUnavailableError)
    async def quota_unavailable_error_handler(
        request: Request,
        exc: QuotaAccountingUnavailableError,
    ) -> JSONResponse:
        logger.error(
            "Quota accounting unavailable (fail-closed): method=%s path=%s",
            request.method,
            request.url.path,
        )
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "detail": str(exc),
                "code": "QUOTA_UNAVAILABLE",
            },
        )

    @app.exception_handler(CodeAtlasError)
    async def code_atlas_error_handler(
        request: Request,
        exc: CodeAtlasError,
    ) -> JSONResponse:
        logger.warning(
            "Application error: method=%s path=%s error=%s",
            request.method,
            request.url.path,
            type(exc).__name__,
        )

        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={
                "detail": str(exc),
                "code": "CODE_ATLAS_ERROR",
            },
        )

    @app.exception_handler(Exception)
    async def unexpected_error_handler(
        request: Request,
        exc: Exception,
    ) -> JSONResponse:
        logger.exception(
            "Unhandled exception: method=%s path=%s",
            request.method,
            request.url.path,
        )

        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "detail": "An unexpected internal server error occurred.",
                "code": "INTERNAL_SERVER_ERROR",
            },
        )
