from typing import Annotated
from uuid import UUID

from app.core.database import get_session
from app.core.security import UserRole, require_role
from app.schemas.support import (
    TicketCreateRequest,
    TicketDetailResponse,
    TicketListQuery,
    TicketListResponse,
    TicketResponse,
)
from app.services.ticket_service import CustomerNotFoundError, TicketService
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/api/v1/tickets", tags=["tickets"])


@router.get(
    "",
    response_model=TicketListResponse,
    dependencies=[Depends(require_role(UserRole.VIEWER))],
)
async def list_tickets(
    query: Annotated[TicketListQuery, Depends()],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> TicketListResponse:
    return await TicketService(session).list_tickets(query)


@router.post(
    "",
    response_model=TicketResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_role(UserRole.AGENT))],
)
async def create_ticket(
    request: TicketCreateRequest,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> TicketResponse:
    try:
        return await TicketService(session).create_ticket(request)
    except CustomerNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Customer not found",
        ) from error


@router.get(
    "/{ticket_id}",
    response_model=TicketDetailResponse,
    dependencies=[Depends(require_role(UserRole.VIEWER))],
)
async def get_ticket(
    ticket_id: UUID,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> TicketDetailResponse:
    ticket = await TicketService(session).get_ticket(ticket_id)
    if ticket is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Ticket not found",
        )
    return ticket
