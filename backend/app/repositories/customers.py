from app.models.entities import Customer, CustomerMemory, Subscription, Workspace
from app.repositories.base import BaseRepository
from sqlalchemy import func, or_, select


class CustomerRepository(BaseRepository[Customer]):
    model = Customer

    async def get_by_email(self, email: str) -> Customer | None:
        result = await self.session.scalars(
            select(Customer).where(Customer.email == email)
        )
        return result.first()

    async def list_filtered_with_plan_names(
        self,
        *,
        search: str | None = None,
        offset: int = 0,
        limit: int = 20,
    ) -> list[tuple[Customer, str | None]]:
        self._validate_pagination(offset, limit)
        statement = (
            select(Customer, Subscription.plan)
            .outerjoin(Subscription, Subscription.customer_id == Customer.id)
            .where(*self._search_filters(search))
            .order_by(Customer.created_at.desc(), Customer.id)
            .offset(offset)
            .limit(limit)
        )
        result = await self.session.execute(statement)
        return [(customer, plan_name) for customer, plan_name in result.all()]

    async def count_filtered(self, *, search: str | None = None) -> int:
        result = await self.session.scalar(
            select(func.count(Customer.id)).where(*self._search_filters(search))
        )
        return int(result)

    @staticmethod
    def _search_filters(search: str | None) -> list[object]:
        if not search or not search.strip():
            return []
        pattern = f"%{search.strip()}%"
        return [
            or_(
                Customer.name.ilike(pattern),
                Customer.email.ilike(pattern),
                Customer.company.ilike(pattern),
            )
        ]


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
