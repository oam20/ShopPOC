import time
import uuid

import structlog
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.core.db import check_db_health, get_current_migration
from app.core.errors import error_envelope
from app.core.exception_handlers import register_exception_handlers
from app.core.logging import configure_logging, get_logger
from app.core.redis import check_redis_health
from app.modules.auth.router import router as auth_router
from app.modules.cart.router import router as cart_router
from app.modules.catalog.router import router as catalog_router
from app.modules.orders.router import router as orders_router
from app.modules.orders.webhook_router import router as webhooks_router
from app.modules.search.router import router as search_router


def create_app() -> FastAPI:
    """Build and configure the FastAPI application."""
    settings = get_settings()
    configure_logging(log_level=settings.log_level, app_env=settings.app_env)
    logger = get_logger(__name__)

    app = FastAPI(
        title="E-Commerce Platform POC API",
        version=settings.app_version,
        docs_url="/docs",
        openapi_url="/openapi.json",
    )

    @app.middleware("http")
    async def csrf_header_middleware(request: Request, call_next) -> Response:
        """Enforce custom CSRF header on state-changing API requests (ADR-005)."""
        if (
            request.url.path.startswith("/api/v1/")
            and request.url.path != "/api/v1/webhooks/stripe"
            and request.method not in {"GET", "HEAD", "OPTIONS"}
        ):
            has_csrf_header = bool(
                request.headers.get("X-Requested-With") or request.headers.get("X-CSRF-Token")
            )
            if not has_csrf_header:
                return JSONResponse(
                    status_code=403,
                    content=error_envelope(
                        code="CSRF_HEADER_MISSING",
                        message="Missing required X-Requested-With or X-CSRF-Token header",
                    ),
                )
        return await call_next(request)

    @app.middleware("http")
    async def request_context_middleware(request: Request, call_next) -> Response:
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=request_id)

        start = time.perf_counter()
        response = await call_next(request)
        latency_ms = round((time.perf_counter() - start) * 1000, 2)

        response.headers["X-Request-ID"] = request_id
        if request.url.path != "/healthz":
            logger.info(
                "http_request",
                method=request.method,
                path=request.url.path,
                status=response.status_code,
                latency_ms=latency_ms,
            )
        return response

    # Register CORS last so it wraps all responses (including 403 CSRF errors)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)

    app.include_router(auth_router, prefix="/api/v1")
    app.include_router(catalog_router, prefix="/api/v1")
    app.include_router(search_router, prefix="/api/v1")
    app.include_router(cart_router, prefix="/api/v1")
    app.include_router(orders_router, prefix="/api/v1")
    app.include_router(webhooks_router, prefix="/api/v1")

    @app.get("/healthz", tags=["ops"])
    def healthz() -> dict[str, str]:
        """Liveness probe: confirms the Python process is alive."""
        return {"status": "ok"}

    @app.get("/readyz", tags=["ops"])
    def readyz() -> JSONResponse:
        """Readiness probe: confirms PostgreSQL, Redis, and DB migrations are ready."""
        db_ok = check_db_health()
        redis_ok = check_redis_health()
        migration_rev = get_current_migration() if db_ok else None
        all_ok = db_ok and redis_ok and (migration_rev is not None)
        status_code = 200 if all_ok else 503
        return JSONResponse(
            status_code=status_code,
            content={
                "status": "ready" if all_ok else "degraded",
                "checks": {
                    "postgres": "ok" if db_ok else "error",
                    "redis": "ok" if redis_ok else "error",
                    "migration": migration_rev or "missing",
                },
            },
        )

    @app.get("/version", tags=["ops"])
    def version() -> dict[str, str]:
        """Build metadata: shows which version and git commit is running."""
        return {
            "version": settings.app_version,
            "git_sha": settings.git_sha,
            "env": settings.app_env,
        }

    return app


app = create_app()
