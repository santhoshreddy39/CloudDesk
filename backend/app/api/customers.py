from typing import Annotated
from uuid import UUID

from app.core.database import get_session
from app.core.security import UserRole, require_role
from app.schemas.support import (
    CustomerDetailResponse,
    CustomerListQuery,
    CustomerListResponse,
)
from app.services.customer_service import CustomerService
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/api/v1/customers", tags=["customers"])


@router.get(
    "",
    response_model=CustomerListResponse,
    dependencies=[Depends(require_role(UserRole.VIEWER))],
)
async def list_customers(
    query: Annotated[CustomerListQuery, Depends()],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> CustomerListResponse:
    return await CustomerService(session).list_customers(query)


@router.get(
    "/{customer_id}",
    response_model=CustomerDetailResponse,
    dependencies=[Depends(require_role(UserRole.VIEWER))],
)
async def get_customer(
    customer_id: UUID,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> CustomerDetailResponse:
    customer = await CustomerService(session).get_customer(customer_id)
    if customer is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Customer not found",
        )
    return customer
