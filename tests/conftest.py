import os
import tempfile
from pathlib import Path
from uuid import uuid4


_test_database = (
    Path(tempfile.gettempdir()) / f"clouddesk-test-{uuid4().hex}.db"
)

os.environ.update(
    {
        "DEMO_MODE": "true",
        "ENVIRONMENT": "test",
        "DATABASE_URL": f"sqlite+aiosqlite:///{_test_database.as_posix()}",
        "CHECKPOINT_DB_PATH": ":memory:",
        "REDIS_URL": "",
        "USE_FAKE_REDIS": "true",
        "LLM_PROVIDER": "fake",
        "LLM_API_KEY": "",
        "LLM_MODEL": "fake",
        "VECTOR_STORE": "memory",
        "QDRANT_URL": "",
        "QDRANT_API_KEY": "",
        "LANGCHAIN_TRACING_V2": "false",
        "LANGCHAIN_API_KEY": "",
    }
)

for _provider_key in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY"):
    os.environ.pop(_provider_key, None)


def pytest_sessionfinish(session: object, exitstatus: int) -> None:
    del session, exitstatus
    for suffix in ("", "-wal", "-shm"):
        Path(f"{_test_database}{suffix}").unlink(missing_ok=True)
