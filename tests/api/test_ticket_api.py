import json
import unittest
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4

import jwt
from app.core.config import get_settings
from app.core.database import create_database_engine, create_tables, get_session
from app.main import create_app
from app.middleware.audit import AuditMiddleware
from app.middleware.rate_limit import RateLimitMiddleware
from app.models.entities import Customer
from app.repositories import (
    CustomerRepository,
    SubscriptionRepository,
    TicketMessageRepository,
    TicketRepository,
    WorkspaceRepository,
)
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.types import Message, Scope


class TicketApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.engine = create_database_engine("sqlite+aiosqlite:///:memory:")
        await create_tables(self.engine)
        self.session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
            self.engine,
            expire_on_commit=False,
        )
        self.application = create_app()
        self.api = self.application.app.app.app.app
        self.rate_limiter: RateLimitMiddleware = self.application.app.app
        audit_middleware: AuditMiddleware = self.rate_limiter.app
        audit_middleware.session_factory = self.session_factory
        self.api.dependency_overrides[get_session] = self.override_session

    async def asyncTearDown(self) -> None:
        await self.rate_limiter.close()
        await self.engine.dispose()

    async def override_session(self) -> AsyncIterator[AsyncSession]:
        async with self.session_factory() as session:
            yield session

    def _token(self, role: str = "agent") -> str:
        now = datetime.now(UTC)
        return jwt.encode(
            {
                "sub": str(uuid4()),
                "aud": "authenticated",
                "exp": now + timedelta(hours=1),
                "app_metadata": {"role": role},
            },
            get_settings().effective_jwt_secret,
            algorithm="HS256",
        )

    async def _request(
        self,
        method: str,
        url: str,
        *,
        role: str | None = "agent",
        body: dict[str, Any] | None = None,
    ) -> tuple[int, dict[str, Any], dict[bytes, bytes]]:
        parsed_url = urlsplit(url)
        raw_body = json.dumps(body).encode("utf-8") if body is not None else b""
        headers = [(b"x-request-id", b"ticket-api-test")]
        if body is not None:
            headers.extend(
                [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(raw_body)).encode("ascii")),
                ]
            )
        if role is not None:
            headers.append(
                (
                    b"authorization",
                    f"Bearer {self._token(role)}".encode("ascii"),
                )
            )
        scope: Scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": method,
            "scheme": "http",
            "path": parsed_url.path,
            "raw_path": parsed_url.path.encode("ascii"),
            "query_string": parsed_url.query.encode("ascii"),
            "root_path": "",
            "headers": headers,
            "client": ("127.0.0.1", 12345),
            "server": ("testserver", 80),
        }
        messages: list[Message] = []
        request_sent = False

        async def receive() -> Message:
            nonlocal request_sent
            if request_sent:
                return {"type": "http.disconnect"}
            request_sent = True
            return {
                "type": "http.request",
                "body": raw_body,
                "more_body": False,
            }

        async def send(message: Message) -> None:
            messages.append(message)

        await self.application(scope, receive, send)
        response_start = next(
            message
            for message in messages
            if message["type"] == "http.response.start"
        )
        response_body = b"".join(
            message.get("body", b"")
            for message in messages
            if message["type"] == "http.response.body"
        )
        return (
            response_start["status"],
            json.loads(response_body),
            dict(response_start["headers"]),
        )

    async def _create_customer(self) -> Customer:
        async with self.session_factory() as session:
            customer = await CustomerRepository(session).create(
                id=str(uuid4()),
                name="Taylor Customer",
                email=f"{uuid4()}@example.test",
                company="Example Co",
                region="North America",
                lifetime_value=125.50,
            )
            await session.commit()
            return customer

    async def test_create_ticket_for_each_channel_and_default_channel(self) -> None:
        customer = await self._create_customer()
        channels = ("email", "chat", "web", "api", None)
        ticket_ids = []

        for channel in channels:
            with self.subTest(channel=channel):
                request_body: dict[str, Any] = {
                    "customer_id": customer.id,
                    "subject": "Upload trouble",
                    "body": "Uploads fail for the team.",
                }
                if channel is not None:
                    request_body["channel"] = channel
                status_code, response, headers = await self._request(
                    "POST",
                    "/api/v1/tickets",
                    body=request_body,
                )

                self.assertEqual(status_code, 201)
                self.assertEqual(response["channel"], channel or "email")
                self.assertEqual(response["status"], "new")
                self.assertEqual(response["severity"], "medium")
                self.assertIsNone(response["category"])
                self.assertEqual(response["customer_name"], customer.name)
                self.assertEqual(response["approval_status"], "not_required")
                self.assertIn(b"x-request-id", headers)
                ticket_ids.append(response["id"])

        async with self.session_factory() as session:
            self.assertEqual(await TicketRepository(session).count(), len(channels))
            messages = await TicketMessageRepository(session).list_for_ticket(
                ticket_ids[0]
            )
            self.assertEqual(len(messages), 1)
            self.assertEqual(messages[0].role, "customer")
            self.assertEqual(messages[0].author_name, customer.name)
            self.assertFalse(messages[0].internal)
            self.assertEqual(messages[0].attachments, [])
            self.assertEqual(messages[0].body, "Uploads fail for the team.")

    async def test_list_filters_search_pagination_and_viewer_access(self) -> None:
        customer = await self._create_customer()
        for subject, body in (
            ("Upload trouble", "quota exceeded"),
            ("Login trouble", "cannot sign in"),
            ("Upload follow-up", "upload still failing"),
        ):
            status_code, _, _ = await self._request(
                "POST",
                "/api/v1/tickets",
                body={
                    "customer_id": customer.id,
                    "subject": subject,
                    "body": body,
                },
            )
            self.assertEqual(status_code, 201)

        status_code, response, _ = await self._request(
            "GET",
            "/api/v1/tickets?search=UPLOAD&page=1&page_size=1",
            role="viewer",
        )
        self.assertEqual(status_code, 200)
        self.assertEqual(response["total"], 2)
        self.assertEqual(response["page"], 1)
        self.assertEqual(response["page_size"], 1)
        self.assertEqual(len(response["items"]), 1)
        self.assertEqual(response["items"][0]["customer_name"], customer.name)

        status_code, response, _ = await self._request(
            "GET",
            "/api/v1/tickets?status=new&severity=medium&search=quota",
            role="viewer",
        )
        self.assertEqual(status_code, 200)
        self.assertEqual(response["total"], 1)
        self.assertEqual(response["items"][0]["subject"], "Upload trouble")

    async def test_detail_includes_customer_context_recent_messages_and_history(
        self,
    ) -> None:
        customer = await self._create_customer()
        async with self.session_factory() as session:
            subscription = await SubscriptionRepository(session).create(
                customer_id=customer.id,
                plan="pro",
                seats=5,
                status="active",
                renews_at=None,
                mrr=49.99,
                storage_quota_gb=100,
                storage_used_gb=25,
                api_rate_limit=1000,
            )
            workspace = await WorkspaceRepository(session).create(
                customer_id=customer.id,
                name="Main workspace",
                member_count=5,
                storage_used_gb=25,
                integrations=["slack"],
                sso_enabled=False,
            )
            tickets = TicketRepository(session)
            older_ticket = await tickets.create(
                ticket_number=f"CD-{uuid4().hex[:29].upper()}",
                customer_id=customer.id,
                subject="Previous issue",
                body="Resolved earlier",
                channel="email",
                status="resolved",
                severity="low",
                category="other",
                tags=[],
                escalation_required=False,
                approval_status="not_required",
            )
            current_ticket = await tickets.create(
                ticket_number=f"CD-{uuid4().hex[:29].upper()}",
                customer_id=customer.id,
                subject="Current issue",
                body="Current customer message",
                channel="web",
                status="new",
                severity="medium",
                category=None,
                tags=[],
                escalation_required=False,
                approval_status="not_required",
            )
            await TicketMessageRepository(session).create(
                ticket_id=current_ticket.id,
                role="customer",
                author_name=customer.name,
                body="Current customer message",
                internal=False,
                attachments=[],
            )
            await session.commit()

        status_code, response, _ = await self._request(
            "GET",
            f"/api/v1/tickets/{current_ticket.id}",
            role="viewer",
        )
        self.assertEqual(status_code, 200)
        self.assertEqual(response["customer"]["id"], customer.id)
        self.assertEqual(response["subscription"]["id"], subscription.id)
        self.assertEqual(response["workspaces"][0]["id"], workspace.id)
        self.assertEqual(response["workspaces_total"], 1)
        self.assertEqual(response["messages_total"], 1)
        self.assertEqual(response["messages"][0]["body"], "Current customer message")
        self.assertEqual(response["history_total"], 1)
        self.assertEqual(response["history"][0]["id"], older_ticket.id)

    async def test_missing_resources_validation_and_role_enforcement(self) -> None:
        customer = await self._create_customer()
        status_code, response, _ = await self._request(
            "POST",
            "/api/v1/tickets",
            role="viewer",
            body={
                "customer_id": customer.id,
                "subject": "Cannot create",
                "body": "Viewer cannot create.",
            },
        )
        self.assertEqual(status_code, 403)
        self.assertIsInstance(response["detail"], str)

        status_code, response, _ = await self._request(
            "GET",
            "/api/v1/tickets",
            role=None,
        )
        self.assertEqual(status_code, 401)
        self.assertIsInstance(response["detail"], str)

        status_code, response, _ = await self._request(
            "POST",
            "/api/v1/tickets",
            body={
                "customer_id": str(uuid4()),
                "subject": "Missing customer",
                "body": "Unknown customer.",
            },
        )
        self.assertEqual(status_code, 404)
        self.assertEqual(response["detail"], "Customer not found")

        status_code, response, _ = await self._request(
            "POST",
            "/api/v1/tickets",
            body={
                "customer_id": customer.id,
                "subject": "   ",
                "body": " ",
            },
        )
        self.assertEqual(status_code, 422)
        self.assertIsInstance(response["detail"], str)

        status_code, response, _ = await self._request(
            "GET",
            f"/api/v1/tickets/{uuid4()}",
            role="viewer",
        )
        self.assertEqual(status_code, 404)
        self.assertEqual(response["detail"], "Ticket not found")

        status_code, response, _ = await self._request(
            "GET",
            "/api/v1/tickets?status=unknown",
            role="viewer",
        )
        self.assertEqual(status_code, 422)
        self.assertIsInstance(response["detail"], str)

        async with self.session_factory() as session:
            self.assertEqual(await TicketRepository(session).count(), 0)

    async def test_initial_message_failure_rolls_back_ticket_creation(self) -> None:
        customer = await self._create_customer()
        with patch(
            "app.services.ticket_service.TicketMessageRepository.create",
            side_effect=RuntimeError("message insert failed"),
        ), self.assertRaisesRegex(RuntimeError, "message insert failed"):
            await self._request(
                "POST",
                "/api/v1/tickets",
                body={
                    "customer_id": customer.id,
                    "subject": "Atomic create",
                    "body": "The initial message must be persisted too.",
                },
            )

        async with self.session_factory() as session:
            self.assertEqual(await TicketRepository(session).count(), 0)
            self.assertEqual(await TicketMessageRepository(session).count(), 0)
