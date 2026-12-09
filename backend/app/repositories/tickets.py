from app.models.entities import Ticket, TicketMessage
from app.repositories.base import BaseRepository
from sqlalchemy import func, or_, select


class TicketRepository(BaseRepository[Ticket]):
    model = Ticket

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
