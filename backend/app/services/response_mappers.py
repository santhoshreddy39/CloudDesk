from app.models.entities import Customer, Ticket
from app.schemas.support import (
    CustomerResponse,
    TicketSummaryResponse,
)


def customer_response(
    customer: Customer,
    plan_name: str | None,
) -> CustomerResponse:
    return CustomerResponse(
        id=customer.id,
        name=customer.name,
        email=customer.email,
        company=customer.company,
        plan_name=plan_name,
        status=customer.status,
        created_at=customer.created_at,
        updated_at=customer.updated_at,
        region=customer.region,
        lifetime_value=customer.lifetime_value,
    )


def ticket_summary_response(
    ticket: Ticket,
    customer_name: str,
) -> TicketSummaryResponse:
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
