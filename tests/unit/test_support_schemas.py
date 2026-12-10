import unittest
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from app.schemas.common import CustomerStatus, SubscriptionPlan, TicketChannel
from app.schemas.support import (
    CustomerListQuery,
    CustomerResponse,
    TicketCreateRequest,
    TicketListQuery,
)
from pydantic import ValidationError


class TicketCreateRequestTests(unittest.TestCase):
    def setUp(self) -> None:
        self.customer_id = uuid4()

    def test_accepts_all_supported_channels_and_defaults_to_email(self) -> None:
        for channel in TicketChannel:
            with self.subTest(channel=channel):
                request = TicketCreateRequest(
                    customer_id=self.customer_id,
                    subject=" Upload issue ",
                    body="Files fail to upload.",
                    channel=channel,
                )
                self.assertEqual(request.subject, "Upload issue")
                self.assertEqual(request.channel, channel)

        request = TicketCreateRequest(
            customer_id=self.customer_id,
            subject="Login issue",
            body="I cannot sign in.",
        )
        self.assertEqual(request.channel, TicketChannel.EMAIL)

    def test_rejects_invalid_channel_and_blank_text(self) -> None:
        with self.assertRaises(ValidationError):
            TicketCreateRequest(
                customer_id=self.customer_id,
                subject="Login issue",
                body="I cannot sign in.",
                channel="sms",
            )

        with self.assertRaises(ValidationError):
            TicketCreateRequest(
                customer_id=self.customer_id,
                subject="   ",
                body="I cannot sign in.",
            )

        with self.assertRaises(ValidationError):
            TicketCreateRequest(
                customer_id=self.customer_id,
                subject="Login issue",
                body="  ",
            )

    def test_rejects_subject_longer_than_storage_limit(self) -> None:
        with self.assertRaises(ValidationError):
            TicketCreateRequest(
                customer_id=self.customer_id,
                subject="x" * 501,
                body="Body",
            )


class SupportQueryAndResponseSchemaTests(unittest.TestCase):
    def test_pagination_defaults_and_bounds_are_shared(self) -> None:
        ticket_query = TicketListQuery()
        customer_query = CustomerListQuery()

        self.assertEqual((ticket_query.page, ticket_query.page_size), (1, 20))
        self.assertEqual((customer_query.page, customer_query.page_size), (1, 20))

        for query_type in (TicketListQuery, CustomerListQuery):
            with self.subTest(query_type=query_type.__name__):
                with self.assertRaises(ValidationError):
                    query_type(page=0)
                with self.assertRaises(ValidationError):
                    query_type(page_size=101)

    def test_customer_money_is_serialized_as_decimal_string(self) -> None:
        now = datetime.now(UTC)
        customer = CustomerResponse(
            id=uuid4(),
            name="Example Customer",
            email="customer@example.test",
            company="Example Co",
            plan_name=SubscriptionPlan.PRO,
            status=CustomerStatus.ACTIVE,
            created_at=now,
            updated_at=now,
            region="North America",
            lifetime_value=Decimal("12.34"),
        )

        self.assertEqual(
            customer.model_dump(mode="json")["lifetime_value"],
            "12.34",
        )
