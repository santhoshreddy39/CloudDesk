from functools import lru_cache
from urllib.parse import urlsplit, urlunsplit

from pydantic import SecretStr, field_serializer
from pydantic_settings import BaseSettings, SettingsConfigDict


def _redact_url_password(value: str | None) -> str | None:
    if value is None:
        return None

    try:
        parts = urlsplit(value)
        if parts.password is None:
            return value
    except ValueError:
        return "**********"

    user_info, separator, host = parts.netloc.rpartition("@")
    if not separator:
        return value

    username = user_info.partition(":")[0]
    return urlunsplit(parts._replace(netloc=f"{username}:**********@{host}"))


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    demo_mode: bool = True
    environment: str = "development"
    cors_origins: list[str] = ["http://localhost:3000"]
    jwt_secret: SecretStr = SecretStr("local-development-only")
    supabase_jwt_secret: SecretStr | None = None

    database_url: str = "sqlite+aiosqlite:///./data/support.db"
    checkpoint_db_path: str = "./data/checkpoints.db"
    redis_url: str = ""
    use_fake_redis: bool = False

    llm_provider: str = "fake"
    llm_api_key: SecretStr | None = None
    llm_model: str = "fake"

    embedding_provider: str = "fake"
    embedding_model: str = "fake"
    embedding_dimensions: int = 384
    vector_store: str = "memory"
    qdrant_url: str | None = None
    qdrant_api_key: SecretStr | None = None
    qdrant_collection: str = "clouddesk_knowledge"

    approval_required_for_refunds: bool = True
    max_refund_without_approval: int = 0
    tool_timeout_seconds: float = 10.0
    rate_limit_per_minute: int = 120
    sample_data_dir: str = "sample_data"

    langchain_tracing_v2: bool = False
    langchain_api_key: SecretStr | None = None
    langchain_project: str = "clouddesk-support"

    @property
    def effective_jwt_secret(self) -> str:
        for secret in (self.supabase_jwt_secret, self.jwt_secret):
            if secret is not None and secret.get_secret_value():
                return secret.get_secret_value()
        return ""

    @field_serializer(
        "jwt_secret",
        "supabase_jwt_secret",
        "llm_api_key",
        "qdrant_api_key",
        "langchain_api_key",
        when_used="always",
    )
    def _redact_secrets(self, value: SecretStr | None) -> str | None:
        return "**********" if value is not None else None

    @field_serializer("database_url", "redis_url", "qdrant_url", when_used="always")
    def _redact_url_passwords(self, value: str | None) -> str | None:
        return _redact_url_password(value)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
