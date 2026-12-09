import json
import logging
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app.core.config import Settings, get_settings
from app.core.logging import JsonFormatter, log_context, setup_logging


class SettingsTests(unittest.TestCase):
    def tearDown(self) -> None:
        get_settings.cache_clear()

    def test_settings_defaults_and_effective_jwt_secret(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            settings = Settings(_env_file=None)

        self.assertTrue(settings.demo_mode)
        self.assertEqual(settings.llm_provider, "fake")
        self.assertEqual(settings.database_url, "sqlite+aiosqlite:///./data/support.db")
        self.assertEqual(settings.effective_jwt_secret, "local-development-only")

    def test_environment_values_are_parsed_and_settings_are_cached(self) -> None:
        get_settings.cache_clear()
        with patch.dict(
            os.environ,
            {"DEMO_MODE": "false", "RATE_LIMIT_PER_MINUTE": "37"},
        ):
            settings = get_settings()
            os.environ["DEMO_MODE"] = "true"

            self.assertFalse(settings.demo_mode)
            self.assertEqual(settings.rate_limit_per_minute, 37)
            self.assertIs(settings, get_settings())

    def test_settings_load_dotenv_values(self) -> None:
        with TemporaryDirectory() as temporary_directory:
            env_file = Path(temporary_directory) / ".env"
            env_file.write_text(
                "DEMO_MODE=false\nRATE_LIMIT_PER_MINUTE=23\n",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {}, clear=True):
                settings = Settings(_env_file=env_file)

        self.assertFalse(settings.demo_mode)
        self.assertEqual(settings.rate_limit_per_minute, 23)

    def test_settings_dump_redacts_secrets_and_url_passwords(self) -> None:
        settings = Settings(
            _env_file=None,
            jwt_secret="jwt-secret",
            supabase_jwt_secret="supabase-secret",
            database_url="postgresql+asyncpg://agent:db-password@db.example/support",
        )

        dumped = settings.model_dump()

        self.assertEqual(settings.effective_jwt_secret, "supabase-secret")
        self.assertEqual(dumped["jwt_secret"], "**********")
        self.assertEqual(dumped["supabase_jwt_secret"], "**********")
        self.assertEqual(
            dumped["database_url"],
            "postgresql+asyncpg://agent:**********@db.example/support",
        )
        self.assertIn("db-password", settings.database_url)


class JsonLoggingTests(unittest.TestCase):
    def test_json_records_always_include_request_and_workflow_ids(self) -> None:
        record = logging.LogRecord(
            "clouddesk.test", logging.INFO, __file__, 1, "ready", (), None
        )

        payload = json.loads(JsonFormatter().format(record))

        self.assertEqual(payload["message"], "ready")
        self.assertIsNone(payload["request_id"])
        self.assertIsNone(payload["workflow_id"])

    def test_nested_log_context_preserves_and_restores_values(self) -> None:
        record = logging.LogRecord(
            "clouddesk.test", logging.INFO, __file__, 1, "ready", (), None
        )

        with log_context(request_id="req-1"):
            with log_context(workflow_id="wf-1"):
                nested = json.loads(JsonFormatter().format(record))
            restored = json.loads(JsonFormatter().format(record))

        outside = json.loads(JsonFormatter().format(record))
        self.assertEqual(
            (nested["request_id"], nested["workflow_id"]), ("req-1", "wf-1")
        )
        self.assertEqual(
            (restored["request_id"], restored["workflow_id"]), ("req-1", None)
        )
        self.assertEqual(
            (outside["request_id"], outside["workflow_id"]), (None, None)
        )

    def test_setup_logging_uses_json_formatter_and_replaces_handlers(self) -> None:
        with patch("app.core.logging.logging.basicConfig") as basic_config:
            setup_logging(logging.DEBUG)

        options = basic_config.call_args.kwargs
        self.assertEqual(options["level"], logging.DEBUG)
        self.assertTrue(options["force"])
        self.assertIsInstance(options["handlers"][0].formatter, JsonFormatter)
