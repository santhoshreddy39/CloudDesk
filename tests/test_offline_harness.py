import os


def test_offline_environment_is_configured_before_app_import() -> None:
    assert os.environ["DEMO_MODE"] == "true"
    assert os.environ["ENVIRONMENT"] == "test"
    assert os.environ["LLM_PROVIDER"] == "fake"
    assert os.environ["VECTOR_STORE"] == "memory"
    assert os.environ["USE_FAKE_REDIS"] == "true"
    assert os.environ["CHECKPOINT_DB_PATH"] == ":memory:"
    assert os.environ["DATABASE_URL"].startswith("sqlite+aiosqlite:///")
    assert os.environ["LANGCHAIN_TRACING_V2"] == "false"
    assert not os.environ.get("OPENAI_API_KEY")
    assert not os.environ.get("ANTHROPIC_API_KEY")


async def test_unmarked_async_tests_use_pytest_asyncio_auto_mode() -> None:
    assert os.environ["LLM_PROVIDER"] == "fake"
