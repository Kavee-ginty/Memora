import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import UUID, uuid4

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from memora.api.errors import install_error_handlers
from memora.api.health import router as health_router
from memora.api.openapi import custom_openapi
from memora.api.rate_limit import RATE_LIMITER, evaluate_request_rate_limit
from memora.api.v1.router import router as v1_router
from memora.api.v1.schemas.errors import ErrorDetail, ErrorEnvelope
from memora.core.config import get_settings
from memora.core.logging import configure_logging, log_context
from memora.core.telemetry import (
    normalize_route_class,
    record_api_request,
    safe_app_version,
    telemetry_span,
)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level, force=False)
    from memora.core.export import monitoring

    if settings.environment in {"staging", "production"}:
        from memora.core.audit import audit_policy_activation

        audit_policy_activation(settings, "api")
    with monitoring("api"):
        yield


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level, force=False)
    RATE_LIMITER.reset()
    app = FastAPI(
        title="Memora API",
        version="0.1.0",
        docs_url="/docs" if settings.docs_enabled else None,
        redoc_url=None,
        lifespan=lifespan,
    )
    app.include_router(health_router)
    app.include_router(v1_router)
    install_error_handlers(app)
    if settings.cors_allowed_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_allowed_origins,
            allow_credentials=False,
            allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=[
                "Authorization",
                "Content-Type",
                "Idempotency-Key",
                "X-Correlation-ID",
                "X-Client-Version",
                "X-Platform",
                "Accept-Language",
            ],
        )

    @app.middleware("http")
    async def request_context(request: Request, call_next: Any) -> Any:
        try:
            correlation_id = UUID(request.headers.get("X-Correlation-ID", ""))
        except ValueError:
            correlation_id = uuid4()
        request_id = uuid4()
        request.state.correlation_id = correlation_id
        request.state.request_id = request_id

        headers = [
            (name, value)
            for name, value in request.scope["headers"]
            if name.lower() != b"x-correlation-id"
        ]
        headers.append((b"x-correlation-id", str(correlation_id).encode("ascii")))
        request.scope["headers"] = headers

        app_version = safe_app_version(request.headers.get("X-Client-Version"))
        platform = request.headers.get("X-Platform")
        started = time.perf_counter()

        with (
            log_context(
                correlation_id=str(correlation_id),
                request_id=str(request_id),
                app_version=app_version,
            ),
            telemetry_span(
                "http.request",
                method=request.method,
                correlation_id=str(correlation_id),
                request_id=str(request_id),
            ),
        ):
            rate_decision = (
                evaluate_request_rate_limit(request) if settings.rate_limit_enabled else None
            )
            if rate_decision is None or rate_decision.allowed:
                response = await call_next(request)
                if settings.rate_limit_enabled and response.status_code == 401:
                    rate_decision = evaluate_request_rate_limit(request, authentication_failed=True)
            if rate_decision is not None and not rate_decision.allowed:
                envelope = ErrorEnvelope(
                    error=ErrorDetail(
                        code="rate_limited",
                        message="Too many requests for this action. Wait and try again.",
                        request_id=str(request_id),
                        field_errors=[],
                        retryable=True,
                        retry_after_seconds=rate_decision.retry_after_seconds,
                        action="retry_later",
                    )
                )
                response = JSONResponse(
                    status_code=429,
                    content=envelope.model_dump(mode="json"),
                    headers={
                        "Retry-After": str(rate_decision.retry_after_seconds),
                        "X-RateLimit-Category": rate_decision.category,
                    },
                )
            latency_ms = (time.perf_counter() - started) * 1000.0
            route_class = normalize_route_class(request)
            record_api_request(
                route_class=route_class,
                method=request.method,
                status_code=response.status_code,
                latency_ms=latency_ms,
                app_version=app_version,
                platform=platform,
            )
            logger.info(
                "http request completed",
                extra={
                    "route_class": route_class,
                    "status_code": response.status_code,
                    "outcome": "ok" if response.status_code < 400 else "error",
                },
            )

        response.headers["X-Correlation-ID"] = str(correlation_id)
        response.headers["X-Request-ID"] = str(request_id)
        if request.url.path.startswith("/v1/"):
            response.headers["Cache-Control"] = "private, no-store"
        return response

    def openapi_schema() -> dict[str, Any]:
        return custom_openapi(app)

    app.openapi = openapi_schema  # type: ignore[method-assign]
    return app


app = create_app()
