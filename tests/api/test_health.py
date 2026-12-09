import asyncio
import json
import unittest
from typing import Any
from unittest.mock import patch
from uuid import UUID

from app.core.config import Settings
from app.main import app


def _request(
    path: str,
    headers: list[tuple[bytes, bytes]] | None = None,
) -> tuple[int, dict[bytes, bytes], Any, Exception | None]:
    async def run() -> tuple[list[dict[str, Any]], Exception | None]:
        messages: list[dict[str, Any]] = []
        received_request = False

        async def receive() -> dict[str, Any]:
            nonlocal received_request
            if not received_request:
                received_request = True
                return {"type": "http.request", "body": b"", "more_body": False}
            return {"type": "http.disconnect"}

        async def send(message: dict[str, Any]) -> None:
            messages.append(message)

        scope: dict[str, Any] = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": (
                "OPTIONS"
                if any(
                    name.lower() == b"access-control-request-method"
                    for name, _ in headers or []
                )
                else "GET"
            ),
            "scheme": "http",
            "path": path,
            "raw_path": path.encode("ascii"),
            "query_string": b"",
            "root_path": "",
            "headers": headers or [],
            "client": ("127.0.0.1", 12345),
            "server": ("testserver", 80),
        }
        try:
            await app(scope, receive, send)
        except RuntimeError as error:
            return messages, error
        return messages, None

    messages, error = asyncio.run(run())
    response_start = next(
        message for message in messages if message["type"] == "http.response.start"
    )
    response_body = b"".join(
        message.get("body", b"")
        for message in messages
        if message["type"] == "http.response.body"
    )
    response_headers = dict(response_start["headers"])
    content_type = response_headers.get(b"content-type", b"")
    body = (
        json.loads(response_body)
        if b"application/json" in content_type
        else response_body
    )
    return response_start["status"], response_headers, body, error


class HealthRouteTests(unittest.TestCase):
    def test_health_returns_service_metadata_and_request_id(self) -> None:
        status, headers, body, error = _request("/health")

        self.assertIsNone(error)
        self.assertEqual(status, 200)
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["service"], "clouddesk-support")
        self.assertEqual(body["version"], "0.1.0")
        UUID(headers[b"x-request-id"].decode("ascii"))

    def test_safe_caller_request_id_is_echoed(self) -> None:
        status, headers, _, error = _request(
            "/health/live",
            headers=[(b"x-request-id", b"trace-123:worker_1")],
        )

        self.assertIsNone(error)
        self.assertEqual(status, 200)
        self.assertEqual(headers[b"x-request-id"], b"trace-123:worker_1")

    def test_invalid_caller_request_ids_are_replaced(self) -> None:
        for invalid_id in (b"contains spaces", b"x" * 129, b"\xff"):
            with self.subTest(invalid_id=invalid_id):
                status, headers, _, error = _request(
                    "/health/live",
                    headers=[(b"x-request-id", invalid_id)],
                )

                self.assertIsNone(error)
                self.assertEqual(status, 200)
                generated_id = headers[b"x-request-id"].decode("ascii")
                UUID(generated_id)
                self.assertNotEqual(generated_id.encode("ascii"), invalid_id)

    def test_live_route_does_not_read_settings(self) -> None:
        with patch("app.api.health.get_settings", side_effect=AssertionError):
            status, headers, body, error = _request("/health/live")

        self.assertIsNone(error)
        self.assertEqual(status, 200)
        self.assertEqual(body, {"status": "alive"})
        self.assertIn(b"x-request-id", headers)

    def test_ready_route_reports_configuration_without_leaking_values(
        self,
    ) -> None:
        settings = Settings(_env_file=None)
        with patch("app.api.health.get_settings", return_value=settings):
            status, _, body, error = _request("/health/ready")

        self.assertIsNone(error)
        self.assertEqual(status, 200)
        self.assertEqual(body["status"], "ready")
        self.assertEqual(
            {name: check["status"] for name, check in body["checks"].items()},
            {
                "database": "ok",
                "redis": "ok",
                "vector_store": "ok",
                "llm": "ok",
            },
        )

        incomplete = Settings(
            _env_file=None,
            database_url="",
            redis_url="https://user:redis-password@redis.internal",
            vector_store="qdrant",
            qdrant_url=None,
            llm_provider="openai",
            llm_api_key=None,
        )
        with patch("app.api.health.get_settings", return_value=incomplete):
            status, _, body, error = _request("/health/ready")

        self.assertIsNone(error)
        self.assertEqual(status, 503)
        self.assertEqual(body["status"], "degraded")
        self.assertNotIn("redis-password", json.dumps(body))
        self.assertNotIn("redis.internal", json.dumps(body))

    def test_cors_exposes_request_id_header(self) -> None:
        status, headers, _, error = _request(
            "/health/live",
            headers=[(b"origin", b"http://localhost:3000")],
        )

        self.assertIsNone(error)
        self.assertEqual(status, 200)
        self.assertIn(
            b"x-request-id",
            headers[b"access-control-expose-headers"].lower(),
        )

    def test_preflight_response_has_request_id(self) -> None:
        status, headers, _, error = _request(
            "/health/live",
            headers=[
                (b"origin", b"http://localhost:3000"),
                (b"access-control-request-method", b"GET"),
            ],
        )

        self.assertIsNone(error)
        self.assertEqual(status, 200)
        UUID(headers[b"x-request-id"].decode("ascii"))

    def test_not_found_and_internal_error_responses_have_request_ids(self) -> None:
        not_found_status, not_found_headers, _, error = _request("/missing")
        self.assertIsNone(error)
        self.assertEqual(not_found_status, 404)
        self.assertIn(b"x-request-id", not_found_headers)

        with patch(
            "app.api.health.get_settings",
            side_effect=RuntimeError("private diagnostic detail"),
        ):
            with self.assertLogs("app.main", level="ERROR"):
                status, headers, body, error = _request("/health")

        self.assertIsInstance(error, RuntimeError)
        self.assertEqual(status, 500)
        self.assertEqual(body, {"detail": "Internal server error"})
        self.assertIn(b"x-request-id", headers)
