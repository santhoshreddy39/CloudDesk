import unittest
from datetime import UTC, datetime

from app.core.database import create_database_engine, create_tables
from app.repositories import (
    ApprovalRequestRepository,
    AuditLogRepository,
    CustomerMemoryRepository,
    CustomerRepository,
    EscalationRepository,
    IncidentRepository,
    ProductRepository,
    ProfileRepository,
    ResolutionActionRepository,
    SubscriptionRepository,
    SupportArticleRepository,
    TicketMessageRepository,
    TicketRepository,
    WorkflowEventRepository,
    WorkflowRunRepository,
    WorkspaceRepository,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker


class RepositoryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.engine = create_database_engine("sqlite+aiosqlite:///:memory:")
        await create_tables(self.engine)
        self.session_factory = async_sessionmaker(
            self.engine,
            expire_on_commit=False,
        )

    async def asyncTearDown(self) -> None:
        await self.engine.dispose()

    async def test_base_crud_uses_flush_and_respects_caller_transaction(self) -> None:
        async with self.session_factory() as session:
            repository = CustomerRepository(session)
            customer = await repository.create(
                name="Example Customer",
                email="customer@example.test",
            )
            customer_id = customer.id
            self.assertIsNotNone(customer_id)

            self.assertEqual(await repository.count(), 1)
            self.assertEqual(await repository.get(customer_id), customer)
            self.assertEqual(
                await repository.get_by_email("customer@example.test"),
                customer,
            )

            updated = await repository.update(customer_id, {"name": "Updated"})
            self.assertEqual(updated.name, "Updated")
            with self.assertRaises(ValueError):
                await repository.update(customer_id, {"missing_field": "value"})

            await session.rollback()
            self.assertIsNone(await repository.get(customer_id))
            self.assertEqual(await repository.count(), 0)

    async def test_ticket_filters_search_and_count_share_the_same_conditions(self) -> None:
        async with self.session_factory() as session:
            customer = await CustomerRepository(session).create(
                name="Example Customer",
                email="customer@example.test",
            )
            repository = TicketRepository(session)
            await repository.create(
                ticket_number="CD-1001",
                customer_id=customer.id,
                subject="SSO login fails",
                body="Unable to sign in",
                channel="email",
                status="new",
                severity="high",
            )
            await repository.create(
                ticket_number="CD-1002",
                customer_id=customer.id,
                subject="Storage warning",
                body="Quota reached",
                channel="web",
                status="resolved",
                severity="low",
            )
            await session.commit()

            filtered = await repository.list_filtered(
                status="new",
                severity="high",
                search="sso",
                offset=0,
                limit=10,
            )
            self.assertEqual([ticket.ticket_number for ticket in filtered], ["CD-1001"])
            self.assertEqual(
                await repository.count_filtered(
                    status="new",
                    severity="high",
                    search="sso",
                ),
                1,
            )

    async def test_customer_subscription_lookup_and_foreign_key_enforcement(self) -> None:
        async with self.session_factory() as session:
            customer = await CustomerRepository(session).create(
                name="Example Customer",
                email="customer@example.test",
            )
            subscriptions = SubscriptionRepository(session)
            subscription = await subscriptions.create(
                customer_id=customer.id,
                plan="pro",
            )
            await session.commit()
            self.assertEqual(
                await subscriptions.get_for_customer(customer.id),
                subscription,
            )

            ticket_repository = TicketRepository(session)
            with self.assertRaises(IntegrityError):
                await ticket_repository.create(
                    ticket_number="CD-9999",
                    customer_id="missing-customer",
                    subject="Invalid relation",
                    body="This should fail",
                    channel="email",
                )
            await session.rollback()

    async def test_invalid_pagination_is_rejected(self) -> None:
        async with self.session_factory() as session:
            repository = CustomerRepository(session)
            with self.assertRaises(ValueError):
                await repository.list(offset=-1)
            with self.assertRaises(ValueError):
                await repository.list(limit=0)

    async def test_create_tables_rejects_postgres_without_migrations(self) -> None:
        postgres_engine = create_database_engine(
            "postgresql+asyncpg://user:password@localhost/clouddesk"
        )
        try:
            with self.assertRaisesRegex(RuntimeError, "database migrations"):
                await create_tables(postgres_engine)
        finally:
            await postgres_engine.dispose()

    async def test_customer_related_repositories_filter_by_customer(self) -> None:
        async with self.session_factory() as session:
            customer = await CustomerRepository(session).create(
                name="Example Customer",
                email="customer@example.test",
            )
            workspaces = WorkspaceRepository(session)
            workspace = await workspaces.create(
                customer_id=customer.id,
                name="Support workspace",
            )
            memory = await CustomerMemoryRepository(session).create(
                customer_id=customer.id,
                memory_type="preference",
                content="Prefers email updates",
            )

            self.assertEqual(await workspaces.list_for_customer(customer.id), [workspace])
            self.assertEqual(
                await CustomerMemoryRepository(session).list_for_customer(customer.id),
                [memory],
            )

    async def test_catalog_repositories_support_slug_search_and_generic_queries(
        self,
    ) -> None:
        async with self.session_factory() as session:
            product = await ProductRepository(session).create(
                slug="team-plan",
                name="Team Plan",
                category="subscription",
            )
            article = await SupportArticleRepository(session).create(
                slug="sso-help",
                title="Troubleshooting SSO",
                category="login_issue",
                content="Check the identity provider settings.",
            )
            await IncidentRepository(session).create(
                title="Login outage",
                severity="high",
            )

            self.assertEqual(
                await ProductRepository(session).get_by_slug("team-plan"),
                product,
            )
            self.assertEqual(
                await SupportArticleRepository(session).search(
                    query="identity provider",
                    category="login_issue",
                ),
                [article],
            )
            self.assertEqual(await IncidentRepository(session).count(), 1)

    async def test_ticket_and_workflow_repositories_retrieve_related_records(self) -> None:
        async with self.session_factory() as session:
            customer = await CustomerRepository(session).create(
                name="Example Customer",
                email="customer@example.test",
            )
            ticket = await TicketRepository(session).create(
                ticket_number="CD-1001",
                customer_id=customer.id,
                subject="SSO login fails",
                body="Unable to sign in",
                channel="email",
            )
            messages = TicketMessageRepository(session)
            earlier_message = await messages.create(
                ticket_id=ticket.id,
                role="customer",
                author_name="Customer",
                body="Sign-in stopped working.",
                created_at=datetime(2026, 1, 1, tzinfo=UTC),
            )
            later_message = await messages.create(
                ticket_id=ticket.id,
                role="agent",
                author_name="Agent",
                body="We are investigating.",
                created_at=datetime(2026, 1, 2, tzinfo=UTC),
            )
            workflow = await WorkflowRunRepository(session).create(
                workflow_id="workflow-1",
                ticket_id=ticket.id,
            )
            event = await WorkflowEventRepository(session).create(
                workflow_id=workflow.workflow_id,
                ticket_id=ticket.id,
                event_type="node_started",
            )
            action = await ResolutionActionRepository(session).create(
                ticket_id=ticket.id,
                workflow_id=workflow.workflow_id,
                tool="update_ticket",
            )
            approval = await ApprovalRequestRepository(session).create(
                ticket_id=ticket.id,
                workflow_id=workflow.workflow_id,
                risk_level="high",
                reason="Approval required",
            )
            escalation = await EscalationRepository(session).create(
                ticket_id=ticket.id,
                team="Identity Support",
                reason="Policy requires escalation",
            )
            await session.commit()

            self.assertEqual(
                await TicketRepository(session).get_by_ticket_number("CD-1001"),
                ticket,
            )
            self.assertEqual(
                await messages.list_for_ticket(ticket.id),
                [earlier_message, later_message],
            )
            self.assertEqual(
                await WorkflowRunRepository(session).get_by_workflow_id(
                    workflow.workflow_id
                ),
                workflow,
            )
            self.assertEqual(
                await WorkflowRunRepository(session).get_latest_for_ticket(ticket.id),
                workflow,
            )
            self.assertEqual(
                await WorkflowEventRepository(session).list_for_workflow(
                    workflow.workflow_id
                ),
                [event],
            )
            self.assertEqual(
                await ResolutionActionRepository(session).list_for_ticket(ticket.id),
                [action],
            )
            self.assertEqual(
                await ApprovalRequestRepository(session).list_for_ticket(
                    ticket.id,
                    status="pending",
                ),
                [approval],
            )
            self.assertEqual(
                await EscalationRepository(session).list_for_ticket(ticket.id),
                [escalation],
            )

    async def test_profile_and_audit_repositories_scope_by_actor(self) -> None:
        async with self.session_factory() as session:
            profile = await ProfileRepository(session).create(
                email="agent@example.test",
                full_name="Demo Agent",
                role="agent",
            )
            audit_log = await AuditLogRepository(session).create(
                actor_id=profile.id,
                method="POST",
                path="/api/v1/tickets",
                status_code=201,
                request_id="request-1",
            )
            await session.commit()

            self.assertEqual(
                await ProfileRepository(session).get_by_email("agent@example.test"),
                profile,
            )
            self.assertEqual(
                await AuditLogRepository(session).list_for_actor(profile.id),
                [audit_log],
            )
