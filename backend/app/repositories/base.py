from collections.abc import Mapping
from typing import Any, Generic, TypeVar

from app.models.entities import Base
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

EntityT = TypeVar("EntityT", bound=Base)


class BaseRepository(Generic[EntityT]):
    model: type[EntityT]

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, entity_id: str) -> EntityT | None:
        return await self.session.get(self.model, entity_id)

    async def list(self, *, offset: int = 0, limit: int = 100) -> list[EntityT]:
        self._validate_pagination(offset, limit)
        statement = (
            select(self.model)
            .order_by(self.model.created_at.desc(), self.model.id)
            .offset(offset)
            .limit(limit)
        )
        result = await self.session.scalars(statement)
        return list(result.all())

    async def create(self, **values: Any) -> EntityT:
        entity = self.model(**values)
        self.session.add(entity)
        await self.session.flush()
        return entity

    async def update(
        self,
        entity_id: str,
        values: Mapping[str, Any],
    ) -> EntityT | None:
        writable_columns = {
            column.key
            for column in self.model.__table__.columns
            if not column.primary_key and column.key not in {"created_at", "updated_at"}
        }
        invalid_columns = set(values) - writable_columns
        if invalid_columns:
            names = ", ".join(sorted(invalid_columns))
            raise ValueError(f"Fields cannot be updated through the repository: {names}")

        entity = await self.get(entity_id)
        if entity is None:
            return None

        for field, value in values.items():
            setattr(entity, field, value)
        await self.session.flush()
        return entity

    async def delete(self, entity_id: str) -> bool:
        entity = await self.get(entity_id)
        if entity is None:
            return False
        await self.session.delete(entity)
        await self.session.flush()
        return True

    async def count(self) -> int:
        result = await self.session.scalar(
            select(func.count()).select_from(self.model)
        )
        return int(result)

    @staticmethod
    def _validate_pagination(offset: int, limit: int) -> None:
        if offset < 0:
            raise ValueError("offset must be zero or greater")
        if limit < 1:
            raise ValueError("limit must be greater than zero")
