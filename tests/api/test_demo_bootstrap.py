import unittest

from app.core.database import AsyncSessionFactory
from app.main import application_lifespan
from app.repositories import (
    CustomerRepository,
    IncidentRepository,
    ProductRepository,
    ProfileRepository,
    SubscriptionRepository,
    SupportArticleRepository,
    TicketMessageRepository,
    TicketRepository,
    WorkspaceRepository,
)
from fastapi import FastAPI


class DemoBootstrapStartupTests(unittest.IsolatedAsyncioTestCase):
    async def test_startup_bootstraps_demo_data_and_repeated_startup_is_safe(self) -> None:
        async with application_lifespan(FastAPI()), AsyncSessionFactory() as session:
            tickets = TicketRepository(session)
            customers = CustomerRepository(session)
            self.assertEqual(await ProfileRepository(session).count(), 3)
            self.assertEqual(await tickets.count(), 13)
            self.assertEqual(await customers.count(), 8)
            self.assertEqual(await SubscriptionRepository(session).count(), 8)
            self.assertEqual(await WorkspaceRepository(session).count(), 8)
            self.assertEqual(await ProductRepository(session).count(), 4)
            self.assertEqual(await IncidentRepository(session).count(), 3)
            self.assertEqual(await SupportArticleRepository(session).count(), 15)
            self.assertEqual(await TicketMessageRepository(session).count(), 13)

            ticket = await tickets.get_by_ticket_number("CD-1002")
            if ticket is None:
                self.fail("CD-1002 was not seeded")
            customer = await customers.get(ticket.customer_id)
            if customer is None:
                self.fail("CD-1002's customer was not seeded")
            self.assertEqual(customer.email, "marcus.chen@example.test")

        async with application_lifespan(FastAPI()), AsyncSessionFactory() as session:
            self.assertEqual(await TicketRepository(session).count(), 13)
            self.assertEqual(await CustomerRepository(session).count(), 8)
