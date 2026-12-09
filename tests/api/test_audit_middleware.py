import json
import unittest
from uuid import uuid4

from app.core.database import create_database_engine, create_tables
from app.core.security import AuthenticatedUser, UserRole
from app.main import create_app
from app.middleware.audit import AuditMiddleware
from app.middleware.rate_limit import RateLimitMiddleware
from app.middleware.request_id import RequestIdMiddleware
from app.models.entities import AuditLog
from app.repositories import AuditLogRepository, ProfileRepository
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send


class AuditMiddlewareTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.engine = create_database_engine("sqlite+aiosqlite:///:memory:")
        await create_tables(self.engine)
        self.session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
            self.engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )

    async def asyncTearDown(self) -> None:
        await self.engine.dispose()

    async def _request(
        self,
        *,
        method: str = "POST",
        path: str = "/api/v1/tickets",
        query_string: bytes = b"token=must-not-be-recorded",
        principal: AuthenticatedUser | None = None,
        app: ASGIApp | None = None,
    ) -> tuple[list[Message], Scope]:
        async def response_app(
            scope: Scope,
            receive: Receive,
            send: Send,
        ) -> None:
            await JSONResponse({"ok": True}, status_code=201)(
                scope,
                receive,
                send,
            )

        scope: Scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": method,
            "scheme": "http",
            "path": path,
            "raw_path": path.encode("ascii"),
            "query_string": query_string,
            "root_path": "",
            "headers": [(b"x-request-id", b"audit-test-1")],
            "client": ("127.0.0.1", 12345),
            "server": ("testserver", 80),
            "state": (
                {"authenticated_user": principal}
                if principal is not None
                else {}
            ),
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

        middleware = RequestIdMiddleware(
            AuditMiddleware(
                app or response_app,
                session_factory=self.session_factory,
            )
        )
        await middleware(scope, receive, send)
        return messages, scope

    async def _audit_logs(self) -> list[AuditLog]:
        async with self.session_factory() as session:
            return await AuditLogRepository(session).list()

    async def test_non_get_request_records_response_and_authenticated_actor(self) -> None:
        actor_id = str(uuid4())
        async with self.session_factory() as session:
            await ProfileRepository(session).create(
                id=actor_id,
                email="audit-agent@example.test",
                full_name="Audit Agent",
                role="agent",
            )
            await session.commit()

        messages, _ = await self._request(
            principal=AuthenticatedUser(actor_id, UserRole.AGENT)
        )
        logs = await self._audit_logs()
        response_start = next(
            message
            for message in messages
            if message["type"] == "http.response.start"
        )

        self.assertEqual(len(logs), 1)
        self.assertEqual(response_start["status"], 201)
        self.assertEqual(dict(response_start["headers"])[b"x-request-id"], b"audit-test-1")
        self.assertEqual(logs[0].actor_id, actor_id)
        self.assertEqual(logs[0].method, "POST")
        self.assertEqual(logs[0].path, "/api/v1/tickets")
        self.assertEqual(logs[0].status_code, 201)
        self.assertEqual(logs[0].request_id, "audit-test-1")
        self.assertEqual(logs[0].details, {})
        self.assertNotIn("token", json.dumps(logs[0].details))

    async def test_get_request_is_not_audited(self) -> None:
        await self._request(method="GET")

        self.assertEqual(await self._audit_logs(), [])

    async def test_authenticated_subject_without_profile_is_stored_as_anonymous(
        self,
    ) -> None:
        await self._request(
            principal=AuthenticatedUser(str(uuid4()), UserRole.AGENT)
        )
        logs = await self._audit_logs()

        self.assertEqual(len(logs), 1)
        self.assertIsNone(logs[0].actor_id)

    async def test_unhandled_application_error_is_audited_as_server_error(self) -> None:
        async def failing_app(
            _scope: Scope,
            _receive: Receive,
            _send: Send,
        ) -> None:
            del _scope, _receive, _send
            raise RuntimeError("request failed")

        with self.assertRaisesRegex(RuntimeError, "request failed"):
            await self._request(app=failing_app)

        logs = await self._audit_logs()
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0].status_code, 500)

    async def test_application_uses_request_id_cors_rate_limit_audit_order(
        self,
    ) -> None:
        application = create_app()
        self.assertIsInstance(application, RequestIdMiddleware)
        cors = application.app
        self.assertIsInstance(cors, CORSMiddleware)
        rate_limiter = cors.app
        self.assertIsInstance(rate_limiter, RateLimitMiddleware)
        audit = rate_limiter.app
        self.assertIsInstance(audit, AuditMiddleware)
        self.assertIsInstance(audit.app, FastAPI)

        await rate_limiter.close()
