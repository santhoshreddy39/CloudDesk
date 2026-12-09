from urllib.parse import urlsplit

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.core.config import Settings, get_settings

router = APIRouter()

SERVICE_NAME = "clouddesk-support"
SERVICE_VERSION = "0.1.0"


def _check(configured: bool, detail: str) -> dict[str, str]:
    if configured:
        return {"status": "ok"}
    return {"status": "error", "detail": detail}


def _has_url_scheme(value: str, schemes: set[str]) -> bool:
    try:
        parsed = urlsplit(value)
        return parsed.scheme in schemes and bool(parsed.hostname)
    except ValueError:
        return False


def _configuration_checks(settings: Settings) -> dict[str, dict[str, str]]:
    database_configured = bool(settings.database_url.strip())
    redis_configured = (
        settings.use_fake_redis
        or not settings.redis_url
        or _has_url_scheme(settings.redis_url, {"redis", "rediss"})
    )
    if settings.vector_store == "memory":
        vector_store_configured = True
    elif settings.vector_store == "qdrant":
        vector_store_configured = bool(settings.qdrant_url) and _has_url_scheme(
            settings.qdrant_url or "", {"http", "https"}
        )
    else:
        vector_store_configured = False

    llm_configured = settings.llm_provider == "fake" or (
        settings.llm_api_key is not None
        and bool(settings.llm_api_key.get_secret_value().strip())
    )

    return {
        "database": _check(database_configured, "DATABASE_URL is not configured"),
        "redis": _check(redis_configured, "REDIS_URL configuration is invalid"),
        "vector_store": _check(
            vector_store_configured,
            "Vector store configuration is incomplete",
        ),
        "llm": _check(
            llm_configured,
            "LLM_API_KEY is required for the selected provider",
        ),
    }


@router.get("/health")
def health() -> dict[str, str]:
    settings = get_settings()
    return {
        "status": "ok",
        "service": SERVICE_NAME,
        "version": SERVICE_VERSION,
        "environment": settings.environment,
    }


@router.get("/health/live")
def live() -> dict[str, str]:
    return {"status": "alive"}


@router.get("/health/ready")
def ready() -> JSONResponse:
    checks = _configuration_checks(get_settings())
    is_ready = all(check["status"] == "ok" for check in checks.values())
    return JSONResponse(
        status_code=200 if is_ready else 503,
        content={
            "status": "ready" if is_ready else "degraded",
            "checks": checks,
        },
    )
