from app.models.entities import Incident, Product, SupportArticle
from app.repositories.base import BaseRepository
from sqlalchemy import or_, select


class ProductRepository(BaseRepository[Product]):
    model = Product

    async def get_by_slug(self, slug: str) -> Product | None:
        result = await self.session.scalars(select(Product).where(Product.slug == slug))
        return result.first()


class SupportArticleRepository(BaseRepository[SupportArticle]):
    model = SupportArticle

    async def get_by_slug(self, slug: str) -> SupportArticle | None:
        result = await self.session.scalars(
            select(SupportArticle).where(SupportArticle.slug == slug)
        )
        return result.first()

    async def search(
        self,
        *,
        query: str | None = None,
        category: str | None = None,
        offset: int = 0,
        limit: int = 100,
    ) -> list[SupportArticle]:
        self._validate_pagination(offset, limit)
        filters: list[object] = []
        if category is not None:
            filters.append(SupportArticle.category == category)
        if query and query.strip():
            pattern = f"%{query.strip()}%"
            filters.append(
                or_(
                    SupportArticle.title.ilike(pattern),
                    SupportArticle.summary.ilike(pattern),
                    SupportArticle.content.ilike(pattern),
                )
            )
        result = await self.session.scalars(
            select(SupportArticle)
            .where(*filters)
            .order_by(SupportArticle.title, SupportArticle.id)
            .offset(offset)
            .limit(limit)
        )
        return list(result.all())


class IncidentRepository(BaseRepository[Incident]):
    model = Incident
