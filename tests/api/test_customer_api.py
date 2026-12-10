import json
import unittest
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any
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
    TicketRepository,
    WorkspaceRepository,
)
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.types import Message, Scope


class CustomerApiTests(unittest.IsolatedAsyncioTestCase):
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

    def _token(self, role: str = "viewer") -> str:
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
        role: str | None = "viewer",
    ) -> tuple[int, dict[str, Any], dict[bytes, bytes]]:
        parsed_url = urlsplit(url)
        headers = [(b"x-request-id", b"customer-api-test")]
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
            return {"type": "http.request", "body": b"", "more_body": False}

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

    async def _create_customer(
        self,
        *,
        name: str,
        email: str | None = None,
        company: str = "Example Company",
    ) -> Customer:
        async with self.session_factory() as session:
            customer = await CustomerRepository(session).create(
                id=str(uuid4()),
                name=name,
                email=email or f"{uuid4()}@example.test",
                company=company,
                status="active",
                region="North America",
                lifetime_value="123.45",
            )
            await session.commit()
            return customer

    async def test_list_search_pagination_and_subscription_plan(self) -> None:
        customer_with_plan = await self._create_customer(
            name="Alex Rivera",
            email="alex@example.test",
            company="Northwind",
        )
        await self._create_customer(
            name="Sam Example",
            email="sam@northwind.test",
            company="Example Systems",
        )
        await self._create_customer(
            name="Jordan Lee",
            email="jordan@acme.test",
            company="Acme",
        )
        async with self.session_factory() as session:
            await SubscriptionRepository(session).create(
                customer_id=customer_with_plan.id,
                plan="pro",
                seats=5,
                status="active",
                renews_at=None,
                mrr="49.99",
                storage_quota_gb=100,
                storage_used_gb=12,
                api_rate_limit=1000,
            )
            await session.commit()

        status_code, response, headers = await self._request(
            "GET",
            "/api/v1/customers?search=EXAMPLE",
        )
        self.assertEqual(status_code, 200)
        self.assertEqual(response["total"], 2)
        self.assertEqual(response["page"], 1)
        self.assertEqual(response["page_size"], 20)
        self.assertEqual(
            {customer["name"] for customer in response["items"]},
            {"Alex Rivera", "Sam Example"},
        )
        plan_by_id = {
            customer["id"]: customer["plan_name"]
            for customer in response["items"]
        }
        self.assertEqual(plan_by_id[customer_with_plan.id], "pro")
        self.assertIn(None, plan_by_id.values())
        self.assertIn(b"x-request-id", headers)

        for search, expected_name in (
            ("Alex", "Alex Rivera"),
            ("alex@", "Alex Rivera"),
            ("Systems", "Sam Example"),
        ):
            with self.subTest(search=search):
                status_code, response, _ = await self._request(
                    "GET",
                    f"/api/v1/customers?search={search}",
                )
                self.assertEqual(status_code, 200)
                self.assertEqual(response["total"], 1)
                self.assertEqual(response["items"][0]["name"], expected_name)

        status_code, response, _ = await self._request(
            "GET",
            "/api/v1/customers?page=2&page_size=1",
            role="agent",
        )
        self.assertEqual(status_code, 200)
        self.assertEqual(response["total"], 3)
        self.assertEqual(response["page"], 2)
        self.assertEqual(response["page_size"], 1)
        self.assertEqual(len(response["items"]), 1)

    async def test_detail_includes_related_records_and_caps_collections(self) -> None:
        customer = await self._create_customer(name="Customer Detail")
        async with self.session_factory() as session:
            subscription = await SubscriptionRepository(session).create(
                customer_id=customer.id,
                plan="business",
                seats=10,
                status="active",
                renews_at=None,
                mrr="99.99",
                storage_quota_gb=500,
                storage_used_gb=100,
                api_rate_limit=5000,
            )
            workspace_repository = WorkspaceRepository(session)
            for workspace_index in range(101):
                await workspace_repository.create(
                    customer_id=customer.id,
                    name=f"Workspace {workspace_index}",
                    member_count=4,
                    storage_used_gb=10,
                    integrations=["slack"],
                    sso_enabled=False,
                )

            ticket_repository = TicketRepository(session)
            for ticket_index in range(12):
                await ticket_repository.create(
                    ticket_number=f"CD-{uuid4().hex[:29].upper()}",
                    customer_id=customer.id,
                    subject=f"Previous request {ticket_index}",
                    body="Customer ticket body",
                    channel="email",
                    status="resolved",
                    severity="low",
                    category="other",
                    tags=[],
                    escalation_required=False,
                    approval_status="not_required",
                )
            await session.commit()

        status_code, response, _ = await self._request(
            "GET",
            f"/api/v1/customers/{customer.id}",
        )
        self.assertEqual(status_code, 200)
        self.assertEqual(response["id"], customer.id)
        self.assertEqual(response["plan_name"], "business")
        self.assertEqual(response["lifetime_value"], "123.45")
        self.assertEqual(response["subscription"]["id"], subscription.id)
        self.assertEqual(len(response["workspaces"]), 100)
        self.assertEqual(response["workspaces_total"], 101)
        self.assertEqual(len(response["tickets"]), 10)
        self.assertEqual(response["tickets_total"], 12)
        self.assertTrue(
            all(ticket["customer_name"] == customer.name for ticket in response["tickets"])
        )

    async def test_missing_customer_auth_and_query_validation(self) -> None:
        status_code, response, _ = await self._request(
            "GET",
            "/api/v1/customers",
            role=None,
        )
        self.assertEqual(status_code, 401)
        self.assertIsInstance(response["detail"], str)

        status_code, response, _ = await self._request(
            "GET",
            f"/api/v1/customers/{uuid4()}",
        )
        self.assertEqual(status_code, 404)
        self.assertEqual(response["detail"], "Customer not found")

        status_code, response, _ = await self._request(
            "GET",
            "/api/v1/customers/not-a-uuid",
        )
        self.assertEqual(status_code, 422)
        self.assertIsInstance(response["detail"], str)

        status_code, response, _ = await self._request(
            "GET",
            "/api/v1/customers?page=0",
        )
        self.assertEqual(status_code, 422)
        self.assertIsInstance(response["detail"], str)

