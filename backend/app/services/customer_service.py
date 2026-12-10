from uuid import UUID

from app.repositories.customers import (
    CustomerRepository,
    SubscriptionRepository,
    WorkspaceRepository,
)
from app.repositories.tickets import TicketRepository
from app.schemas.support import (
    CustomerDetailResponse,
    CustomerListQuery,
    CustomerListResponse,
    SubscriptionResponse,
    WorkspaceResponse,
)
from app.services.response_mappers import customer_response, ticket_summary_response
from sqlalchemy.ext.asyncio import AsyncSession

MAX_CUSTOMER_WORKSPACES = 100
MAX_CUSTOMER_TICKETS = 10


class CustomerService:
    def __init__(self, session: AsyncSession) -> None:
        self.customers = CustomerRepository(session)
        self.subscriptions = SubscriptionRepository(session)
        self.workspaces = WorkspaceRepository(session)
        self.tickets = TicketRepository(session)

    async def list_customers(self, query: CustomerListQuery) -> CustomerListResponse:
        offset = (query.page - 1) * query.page_size
        rows = await self.customers.list_filtered_with_plan_names(
            search=query.search,
            offset=offset,
            limit=query.page_size,
        )
        total = await self.customers.count_filtered(search=query.search)
        return CustomerListResponse(
            items=[
                customer_response(customer, plan_name)
                for customer, plan_name in rows
            ],
            total=total,
            page=query.page,
            page_size=query.page_size,
        )

    async def get_customer(self, customer_id: UUID) -> CustomerDetailResponse | None:
        customer = await self.customers.get(str(customer_id))
        if customer is None:
            return None

        subscription = await self.subscriptions.get_for_customer(customer.id)
        workspace_total = await self.workspaces.count_for_customer(customer.id)
        workspaces = await self.workspaces.list_for_customer(
            customer.id,
            limit=MAX_CUSTOMER_WORKSPACES,
        )
        tickets_total = await self.tickets.count_for_customer(customer.id)
        tickets = await self.tickets.list_for_customer(
            customer.id,
            limit=MAX_CUSTOMER_TICKETS,
        )

        return CustomerDetailResponse(
            **customer_response(
                customer,
                subscription.plan if subscription is not None else None,
            ).model_dump(),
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
            tickets=[
                ticket_summary_response(ticket, customer.name)
                for ticket in tickets
            ],
            tickets_total=tickets_total,
        )
