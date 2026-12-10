from uuid import UUID, uuid4

from app.models.entities import Customer, Subscription, Ticket
from app.repositories.customers import (
    CustomerRepository,
    SubscriptionRepository,
    WorkspaceRepository,
)
from app.repositories.tickets import TicketMessageRepository, TicketRepository
from app.schemas.support import (
    CustomerResponse,
    SubscriptionResponse,
    TicketCreateRequest,
    TicketDetailResponse,
    TicketListQuery,
    TicketListResponse,
    TicketMessageResponse,
    TicketResponse,
    TicketSummaryResponse,
    WorkspaceResponse,
)
from sqlalchemy.ext.asyncio import AsyncSession

MAX_DETAIL_MESSAGES = 100
MAX_DETAIL_WORKSPACES = 100
MAX_TICKET_HISTORY = 10


class CustomerNotFoundError(Exception):
    pass


class TicketService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.tickets = TicketRepository(session)
        self.messages = TicketMessageRepository(session)
        self.customers = CustomerRepository(session)
        self.subscriptions = SubscriptionRepository(session)
        self.workspaces = WorkspaceRepository(session)

    async def create_ticket(self, request: TicketCreateRequest) -> TicketResponse:
        ticket_id = uuid4()
        ticket_number = f"CD-{ticket_id.hex[:29].upper()}"

        async with self.session.begin():
            customer = await self.customers.get(str(request.customer_id))
            if customer is None:
                raise CustomerNotFoundError

            ticket = await self.tickets.create_ticket(
                ticket_id=str(ticket_id),
                ticket_number=ticket_number,
                customer_id=str(request.customer_id),
                subject=request.subject,
                body=request.body,
                channel=request.channel.value,
                status="new",
                severity="medium",
                category=None,
                tags=[],
                escalation_required=False,
                approval_status="not_required",
            )
            await self.messages.create(
                ticket_id=ticket.id,
                role="customer",
                author_name=customer.name,
                body=request.body,
                internal=False,
                attachments=[],
            )
            response = self._ticket_response(ticket, customer.name)

        return response

    async def list_tickets(self, query: TicketListQuery) -> TicketListResponse:
        status_value = query.status.value if query.status is not None else None
        severity_value = query.severity.value if query.severity is not None else None
        offset = (query.page - 1) * query.page_size
        rows = await self.tickets.list_filtered_with_customer_names(
            status=status_value,
            severity=severity_value,
            search=query.search,
            offset=offset,
            limit=query.page_size,
        )
        total = await self.tickets.count_filtered(
            status=status_value,
            severity=severity_value,
            search=query.search,
        )
        return TicketListResponse(
            items=[
                self._ticket_summary(ticket, customer_name)
                for ticket, customer_name in rows
            ],
            total=total,
            page=query.page,
            page_size=query.page_size,
        )

    async def get_ticket(self, ticket_id: UUID) -> TicketDetailResponse | None:
        ticket = await self.tickets.get(str(ticket_id))
        if ticket is None:
            return None

        customer = await self.customers.get(ticket.customer_id)
        if customer is None:
            raise RuntimeError("Ticket references a missing customer")

        subscription = await self.subscriptions.get_for_customer(customer.id)
        message_total = await self.messages.count_for_ticket(ticket.id)
        message_offset = max(0, message_total - MAX_DETAIL_MESSAGES)
        messages = await self.messages.list_for_ticket(
            ticket.id,
            offset=message_offset,
            limit=MAX_DETAIL_MESSAGES,
        )
        workspace_total = await self.workspaces.count_for_customer(customer.id)
        workspaces = await self.workspaces.list_for_customer(
            customer.id,
            limit=MAX_DETAIL_WORKSPACES,
        )
        history_total = max(0, await self.tickets.count_for_customer(customer.id) - 1)
        history_rows = await self.tickets.list_for_customer(
            customer.id,
            limit=min(history_total + 1, MAX_TICKET_HISTORY + 1),
        )
        history = [
            self._ticket_summary(previous, customer.name)
            for previous in history_rows
            if previous.id != ticket.id
        ][:MAX_TICKET_HISTORY]

        return TicketDetailResponse(
            **self._ticket_response(ticket, customer.name).model_dump(),
            messages=[
                TicketMessageResponse.model_validate(message)
                for message in messages
            ],
            messages_total=message_total,
            customer=self._customer_response(customer, subscription),
            subscription=(
                SubscriptionResponse.model_validate(subscription)
                if subscription is not None
                else None
            ),
            workspaces=[
                WorkspaceResponse.model_validate(workspace)
                for workspace in workspaces
            ],
            workspaces_total=workspace_total,
            history=history,
            history_total=history_total,
        )

    @staticmethod
    def _ticket_summary(ticket: Ticket, customer_name: str) -> TicketSummaryResponse:
        return TicketSummaryResponse(
            id=ticket.id,
            ticket_number=ticket.ticket_number,
            subject=ticket.subject,
            status=ticket.status,
            severity=ticket.severity,
            category=ticket.category,
            customer_id=ticket.customer_id,
            customer_name=customer_name,
            channel=ticket.channel,
            created_at=ticket.created_at,
            updated_at=ticket.updated_at,
            escalation_required=ticket.escalation_required,
            approval_status=ticket.approval_status,
        )

    @classmethod
    def _ticket_response(cls, ticket: Ticket, customer_name: str) -> TicketResponse:
        return TicketResponse(
            **cls._ticket_summary(ticket, customer_name).model_dump(),
            body=ticket.body,
            assigned_to=ticket.assigned_to,
            resolved_at=ticket.resolved_at,
            tags=ticket.tags,
        )

    @staticmethod
    def _customer_response(
        customer: Customer,
        subscription: Subscription | None,
    ) -> CustomerResponse:
        return CustomerResponse(
            id=customer.id,
            name=customer.name,
            email=customer.email,
            company=customer.company,
            plan_name=subscription.plan if subscription is not None else None,
            status=customer.status,
            created_at=customer.created_at,
            updated_at=customer.updated_at,
            region=customer.region,
            lifetime_value=customer.lifetime_value,
        )
