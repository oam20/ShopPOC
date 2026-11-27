import uuid
from datetime import datetime

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.modules.catalog.models import Category, Product, ProductVariant


class CatalogRepository:
    """Database access for Catalog tables only (categories, products, variants, images)."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def list_active_categories(self) -> list[Category]:
        stmt = (
            select(Category)
            .where(Category.is_active.is_(True))
            .order_by(Category.sort_order.asc(), Category.name.asc())
        )
        return list(self.db.scalars(stmt).all())

    def get_active_category_by_slug(self, slug: str) -> Category | None:
        stmt = select(Category).where(Category.slug == slug, Category.is_active.is_(True))
        return self.db.scalar(stmt)

    def get_descendant_category_ids(self, root_id: uuid.UUID) -> list[uuid.UUID]:
        """Return root_id plus active child/grandchild category ids (hierarchy depth <= 3)."""
        categories = self.list_active_categories()
        children_map: dict[uuid.UUID | None, list[uuid.UUID]] = {}
        for cat in categories:
            children_map.setdefault(cat.parent_id, []).append(cat.id)

        result: list[uuid.UUID] = []
        queue = [root_id]
        while queue:
            current = queue.pop(0)
            result.append(current)
            queue.extend(children_map.get(current, []))
        return result

    def list_active_products(
        self,
        *,
        category_ids: list[uuid.UUID] | None = None,
        cursor_created_at: datetime | None = None,
        cursor_id: uuid.UUID | None = None,
        limit: int = 20,
    ) -> list[Product]:
        stmt = (
            select(Product)
            .options(
                joinedload(Product.category),
                selectinload(Product.variants),
                selectinload(Product.images),
            )
            .where(Product.is_active.is_(True))
        )

        if category_ids:
            stmt = stmt.where(Product.category_id.in_(category_ids))

        if cursor_created_at is not None and cursor_id is not None:
            stmt = stmt.where(
                or_(
                    Product.created_at < cursor_created_at,
                    and_(Product.created_at == cursor_created_at, Product.id < cursor_id),
                )
            )

        stmt = stmt.order_by(Product.created_at.desc(), Product.id.desc()).limit(limit + 1)
        return list(self.db.scalars(stmt).unique().all())

    def get_active_product_by_slug(self, slug: str) -> Product | None:
        stmt = (
            select(Product)
            .options(
                joinedload(Product.category),
                selectinload(Product.variants),
                selectinload(Product.images),
            )
            .where(Product.slug == slug, Product.is_active.is_(True))
        )
        return self.db.scalar(stmt)

    def get_active_variants_by_ids(self, variant_ids: list[uuid.UUID]) -> list[ProductVariant]:
        if not variant_ids:
            return []
        stmt = (
            select(ProductVariant)
            .join(Product, Product.id == ProductVariant.product_id)
            .options(joinedload(ProductVariant.product).selectinload(Product.images))
            .where(
                ProductVariant.id.in_(variant_ids),
                ProductVariant.is_active.is_(True),
                Product.is_active.is_(True),
            )
        )
        return list(self.db.scalars(stmt).unique().all())
