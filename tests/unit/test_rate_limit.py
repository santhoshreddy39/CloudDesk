import json
import unittest
from unittest.mock import patch

from app.core.config import Settings
from app.core.redis import create_redis_client
from app.middleware.rate_limit import RateLimitMiddleware
from app.middleware.request_id import RequestIdMiddleware
from fakeredis.aioredis import FakeRedis
from redis.asyncio import Redis
from redis.exceptions import RedisError
from starlette.responses import JSONResponse
from starlette.types import Message, Receive, Scope, Send


class RateLimitMiddlewareTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.redis = FakeRedis(decode_responses=True)
        self.now = 180.0
        self.application_calls = 0

        async def app(scope: Scope, receive: Receive, send: Send) -> None:
            self.application_calls += 1
            await JSONResponse({"ok": True})(scope, receive, send)

        self.middleware = RequestIdMiddleware(
            RateLimitMiddleware(
                app,
                redis_client=self.redis,
                limit=1,
                window_seconds=60,
                clock=lambda: self.now,
            )
        )

    async def asyncTearDown(self) -> None:
        await self.redis.aclose()

    async def _request(
        self,
        client_address: str = "203.0.113.10",
        headers: list[tuple[bytes, bytes]] | None = None,
    ) -> list[Message]:
        scope: Scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": "/health",
            "raw_path": b"/health",
            "query_string": b"",
            "root_path": "",
            "headers": headers or [],
            "client": (client_address, 12345),
            "server": ("testserver", 80),
        }
        messages: list[Message] = []

        async def receive() -> Message:
            return {
                "type": "http.request",
                "body": b"",
                "more_body": False,
            }

        async def send(message: Message) -> None:
            messages.append(message)

        await self.middleware(scope, receive, send)
        return messages

    @staticmethod
    def _response(messages: list[Message]) -> tuple[int, dict[bytes, bytes], dict]:
        start = next(
            message
            for message in messages
            if message["type"] == "http.response.start"
        )
        body = next(
            message
            for message in messages
            if message["type"] == "http.response.body"
        )
        headers = dict(start.get("headers", []))
        return start["status"], headers, json.loads(body["body"])

    async def test_fixed_window_limit_resets_and_returns_retry_after(self) -> None:
        first_status, _, _ = self._response(await self._request())
        limited_status, headers, body = self._response(
            await self._request(
                headers=[(b"x-request-id", b"rate-limit-test")]
            )
        )

        self.assertEqual(first_status, 200)
        self.assertEqual(limited_status, 429)
        self.assertEqual(headers[b"retry-after"], b"60")
        self.assertEqual(headers[b"x-request-id"], b"rate-limit-test")
        self.assertEqual(body["detail"], "Rate limit exceeded")
        self.assertEqual(self.application_calls, 1)

        self.now = 240.0
        next_window_status, _, _ = self._response(await self._request())

        self.assertEqual(next_window_status, 200)
        self.assertEqual(self.application_calls, 2)

    async def test_quota_uses_transport_address_not_forwarded_header(self) -> None:
        first_status, _, _ = self._response(
            await self._request(
                headers=[(b"x-forwarded-for", b"203.0.113.20")]
            )
        )
        same_client_status, _, _ = self._response(
            await self._request(
                headers=[(b"x-forwarded-for", b"203.0.113.30")]
            )
        )
        another_client_status, _, _ = self._response(
            await self._request(client_address="203.0.113.11")
        )

        self.assertEqual(first_status, 200)
        self.assertEqual(same_client_status, 429)
        self.assertEqual(another_client_status, 200)

    async def test_redis_failure_fails_closed_with_service_unavailable(self) -> None:
        with patch.object(
            self.redis,
            "eval",
            side_effect=RedisError("unavailable"),
        ):
            status, headers, body = self._response(await self._request())

        self.assertEqual(status, 503)
        self.assertEqual(headers[b"retry-after"], b"1")
        self.assertIn("temporarily unavailable", body["detail"])
        self.assertEqual(self.application_calls, 0)


class RedisClientFactoryTests(unittest.IsolatedAsyncioTestCase):
    async def test_empty_url_uses_fake_redis(self) -> None:
        client = create_redis_client(
            Settings(_env_file=None, redis_url="", use_fake_redis=False)
        )

        self.assertIsInstance(client, Redis)
        await client.aclose()

    async def test_fake_redis_setting_overrides_configured_url(self) -> None:
        client = create_redis_client(
            Settings(
                _env_file=None,
                redis_url="redis://localhost:6379/0",
                use_fake_redis=True,
            )
        )

        self.assertIsInstance(client, Redis)
        await client.aclose()

    async def test_configured_url_creates_real_redis_client(self) -> None:
        client = create_redis_client(
            Settings(
                _env_file=None,
                redis_url="redis://localhost:6379/0",
                use_fake_redis=False,
            )
        )

        self.assertIsInstance(client, Redis)
        self.assertNotIsInstance(client, FakeRedis)
        await client.aclose()
