import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from app.api.customers import router as customers_router
from app.api.health import SERVICE_NAME, SERVICE_VERSION
from app.api.health import router as health_router
from app.api.knowledge import router as knowledge_router
from app.api.tickets import router as tickets_router
from app.core.config import get_settings
from app.core.database import create_tables, dispose_engine, engine
from app.core.logging import setup_logging
from app.middleware.audit import AuditMiddleware
from app.middleware.rate_limit import RateLimitMiddleware
from app.middleware.request_id import RequestIdMiddleware
from app.services.knowledge_service import (
    KnowledgeRuntime,
    create_knowledge_runtime,
)
from app.services.seed_service import bootstrap_demo_data
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp

logger = logging.getLogger(__name__)


@asynccontextmanager
async def application_lifespan(api: FastAPI) -> AsyncGenerator[None, None]:
    knowledge_runtime: KnowledgeRuntime | None = None
    try:
        if engine.dialect.name == "sqlite":
            await create_tables()
        if get_settings().demo_mode:
            await bootstrap_demo_data()
        knowledge_runtime = await create_knowledge_runtime()
        api.state.knowledge_runtime = knowledge_runtime
        yield
    finally:
        try:
            try:
                if knowledge_runtime is not None:
                    await knowledge_runtime.aclose()
            finally:
                rate_limiter = getattr(api.state, "rate_limit_middleware", None)
                if rate_limiter is not None:
                    await rate_limiter.close()
        finally:
            await dispose_engine()


async def _internal_server_error(
    request: Request,
    exception: Exception,
) -> JSONResponse:
    logger.error(
        "Unhandled %s request (%s)",
        request.method,
        type(exception).__name__,
    )
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error"},
    )


async def _validation_error(
    request: Request,
    exception: RequestValidationError,
) -> JSONResponse:
    del request, exception
    return JSONResponse(
        status_code=422,
        content={"detail": "Request validation failed"},
    )


def create_app() -> ASGIApp:
    settings = get_settings()
    api = FastAPI(
        title=SERVICE_NAME,
        version=SERVICE_VERSION,
        lifespan=application_lifespan,
    )
    api.include_router(health_router)
    api.include_router(customers_router)
    api.include_router(tickets_router)
    api.include_router(knowledge_router)
    api.add_exception_handler(RequestValidationError, _validation_error)
    api.add_exception_handler(Exception, _internal_server_error)

    audit_app = AuditMiddleware(api)
    rate_limit_app = RateLimitMiddleware(audit_app)
    api.state.rate_limit_middleware = rate_limit_app
    cors_app = CORSMiddleware(
        rate_limit_app,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )
    return RequestIdMiddleware(cors_app)


setup_logging()
app = create_app()
