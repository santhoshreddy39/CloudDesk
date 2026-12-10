from app.models.entities import Customer, CustomerMemory, Subscription, Workspace
from app.repositories.base import BaseRepository
from sqlalchemy import func, select


class CustomerRepository(BaseRepository[Customer]):
    model = Customer

    async def get_by_email(self, email: str) -> Customer | None:
        result = await self.session.scalars(
            select(Customer).where(Customer.email == email)
        )
        return result.first()


class SubscriptionRepository(BaseRepository[Subscription]):
    model = Subscription

    async def get_for_customer(self, customer_id: str) -> Subscription | None:
        result = await self.session.scalars(
            select(Subscription).where(Subscription.customer_id == customer_id)
        )
        return result.first()


class WorkspaceRepository(BaseRepository[Workspace]):
    model = Workspace

    async def count_for_customer(self, customer_id: str) -> int:
        result = await self.session.scalar(
            select(func.count(Workspace.id)).where(
                Workspace.customer_id == customer_id
            )
        )
        return int(result)

    async def list_for_customer(
        self,
        customer_id: str,
        *,
        offset: int = 0,
        limit: int = 100,
    ) -> list[Workspace]:
        self._validate_pagination(offset, limit)
        result = await self.session.scalars(
            select(Workspace)
            .where(Workspace.customer_id == customer_id)
            .order_by(Workspace.created_at.desc(), Workspace.id)
            .offset(offset)
            .limit(limit)
        )
        return list(result.all())


class CustomerMemoryRepository(BaseRepository[CustomerMemory]):
    model = CustomerMemory

    async def list_for_customer(
        self,
        customer_id: str,
        *,
        offset: int = 0,
        limit: int = 10,
    ) -> list[CustomerMemory]:
        self._validate_pagination(offset, limit)
        result = await self.session.scalars(
            select(CustomerMemory)
            .where(CustomerMemory.customer_id == customer_id)
            .order_by(CustomerMemory.created_at.desc(), CustomerMemory.id)
            .offset(offset)
            .limit(limit)
        )
        return list(result.all())
