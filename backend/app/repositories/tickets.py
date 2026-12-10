from app.models.entities import Customer, Ticket, TicketMessage
from app.repositories.base import BaseRepository
from sqlalchemy import func, or_, select


class TicketRepository(BaseRepository[Ticket]):
    model = Ticket

    async def create_ticket(
        self,
        *,
        ticket_id: str,
        ticket_number: str,
        customer_id: str,
        subject: str,
        body: str,
        channel: str,
        status: str,
        severity: str,
        category: str | None,
        tags: list[str],
        escalation_required: bool,
        approval_status: str,
    ) -> Ticket:
        ticket = await self.create(
            id=ticket_id,
            ticket_number=ticket_number,
            customer_id=customer_id,
            subject=subject,
            body=body,
            channel=channel,
            status=status,
            severity=severity,
            category=category,
            tags=tags,
            escalation_required=escalation_required,
            approval_status=approval_status,
        )
        await self.session.refresh(ticket)
        return ticket

    async def get_by_ticket_number(self, ticket_number: str) -> Ticket | None:
        result = await self.session.scalars(
            select(Ticket).where(Ticket.ticket_number == ticket_number)
        )
        return result.first()

    async def list_for_customer(
        self,
        customer_id: str,
        *,
        offset: int = 0,
        limit: int = 100,
    ) -> list[Ticket]:
        self._validate_pagination(offset, limit)
        result = await self.session.scalars(
            select(Ticket)
            .where(Ticket.customer_id == customer_id)
            .order_by(Ticket.created_at.desc(), Ticket.id)
            .offset(offset)
            .limit(limit)
        )
        return list(result.all())

    async def count_for_customer(self, customer_id: str) -> int:
        result = await self.session.scalar(
            select(func.count(Ticket.id)).where(Ticket.customer_id == customer_id)
        )
        return int(result)

    async def list_filtered(
        self,
        *,
        status: str | None = None,
        severity: str | None = None,
        search: str | None = None,
        offset: int = 0,
        limit: int = 20,
    ) -> list[Ticket]:
        self._validate_pagination(offset, limit)
        statement = (
            select(Ticket)
            .where(*self._filters(status=status, severity=severity, search=search))
            .order_by(Ticket.created_at.desc(), Ticket.id)
            .offset(offset)
            .limit(limit)
        )
        result = await self.session.scalars(statement)
        return list(result.all())

    async def list_filtered_with_customer_names(
        self,
        *,
        status: str | None = None,
        severity: str | None = None,
        search: str | None = None,
        offset: int = 0,
        limit: int = 20,
    ) -> list[tuple[Ticket, str]]:
        self._validate_pagination(offset, limit)
        statement = (
            select(Ticket, Customer.name)
            .join(Customer, Ticket.customer_id == Customer.id)
            .where(*self._filters(status=status, severity=severity, search=search))
            .order_by(Ticket.created_at.desc(), Ticket.id)
            .offset(offset)
            .limit(limit)
        )
        result = await self.session.execute(statement)
        return [(ticket, customer_name) for ticket, customer_name in result.all()]

    async def count_filtered(
        self,
        *,
        status: str | None = None,
        severity: str | None = None,
        search: str | None = None,
    ) -> int:
        result = await self.session.scalar(
            select(func.count(Ticket.id)).where(
                *self._filters(status=status, severity=severity, search=search)
            )
        )
        return int(result)

    @staticmethod
    def _filters(
        *,
        status: str | None,
        severity: str | None,
        search: str | None,
    ) -> list[object]:
        filters: list[object] = []
        if status is not None:
            filters.append(Ticket.status == status)
        if severity is not None:
            filters.append(Ticket.severity == severity)
        if search and search.strip():
            pattern = f"%{search.strip()}%"
            filters.append(
                or_(
                    Ticket.ticket_number.ilike(pattern),
                    Ticket.subject.ilike(pattern),
                    Ticket.body.ilike(pattern),
                )
            )
        return filters


class TicketMessageRepository(BaseRepository[TicketMessage]):
    model = TicketMessage

    async def count_for_ticket(self, ticket_id: str) -> int:
        result = await self.session.scalar(
            select(func.count(TicketMessage.id)).where(
                TicketMessage.ticket_id == ticket_id
            )
        )
        return int(result)

    async def list_for_ticket(
        self,
        ticket_id: str,
        *,
        offset: int = 0,
        limit: int = 100,
    ) -> list[TicketMessage]:
        self._validate_pagination(offset, limit)
        result = await self.session.scalars(
            select(TicketMessage)
            .where(TicketMessage.ticket_id == ticket_id)
            .order_by(TicketMessage.created_at, TicketMessage.id)
            .offset(offset)
            .limit(limit)
        )
        return list(result.all())
