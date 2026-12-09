from app.models.entities import AuditLog, Profile
from app.repositories.base import BaseRepository
from sqlalchemy import select


class ProfileRepository(BaseRepository[Profile]):
    model = Profile

    async def get_by_email(self, email: str) -> Profile | None:
        result = await self.session.scalars(select(Profile).where(Profile.email == email))
        return result.first()


class AuditLogRepository(BaseRepository[AuditLog]):
    model = AuditLog

    async def list_for_actor(
        self,
        actor_id: str,
        *,
        offset: int = 0,
        limit: int = 100,
    ) -> list[AuditLog]:
        self._validate_pagination(offset, limit)
        result = await self.session.scalars(
            select(AuditLog)
            .where(AuditLog.actor_id == actor_id)
            .order_by(AuditLog.created_at.desc(), AuditLog.id)
            .offset(offset)
            .limit(limit)
        )
        return list(result.all())
