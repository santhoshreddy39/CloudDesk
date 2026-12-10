from collections.abc import Mapping, Sequence
from typing import Any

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

    async def replace_all(self, articles: Sequence[Mapping[str, Any]]) -> None:
        existing_result = await self.session.scalars(select(SupportArticle))
        existing_by_slug = {
            article.slug: article for article in existing_result.all()
        }
        incoming_slugs: set[str] = set()
        for values in articles:
            slug = values.get("slug")
            if not isinstance(slug, str) or not slug:
                raise ValueError("Knowledge article slug must be a non-empty string")
            if slug in incoming_slugs:
                raise ValueError(f"Duplicate knowledge article slug: {slug}")
            incoming_slugs.add(slug)

            existing = existing_by_slug.pop(slug, None)
            if existing is None:
                self.session.add(SupportArticle(**dict(values)))
                continue
            for field in (
                "title",
                "category",
                "tags",
                "summary",
                "content",
                "source",
            ):
                setattr(existing, field, values[field])

        for article in existing_by_slug.values():
            await self.session.delete(article)
        await self.session.flush()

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
