import base64
import json
import uuid
from dataclasses import dataclass
from datetime import datetime

from redis.exceptions import RedisError
from sqlalchemy.orm import Session

from app.core.errors import AppError, NotFoundError
from app.core.logging import get_logger
from app.core.redis import get_redis_client
from app.modules.catalog.models import Product
from app.modules.catalog.repo import CatalogRepository
from app.modules.catalog.schemas import (
    CategoryPublic,
    ProductDetail,
    ProductImagePublic,
    ProductListResponse,
    ProductSummary,
    ProductVariantPublic,
)
from app.modules.inventory.service import InventoryService

logger = get_logger(__name__)

CATEGORIES_CACHE_KEY = "catalog:categories:v1"
CATEGORIES_CACHE_TTL_SEC = 300


@dataclass(frozen=True)
class VariantCartInfo:
    variant_id: uuid.UUID
    sku: str
    variant_name: str | None
    product_id: uuid.UUID
    product_name: str
    product_slug: str
    price_cents: int
    compare_at_price_cents: int | None
    currency: str
    image_url: str | None


def _resolve_image_url(storage_key: str) -> str:
    if storage_key.startswith(("http://", "https://", "/")):
        return storage_key
    return f"/{storage_key}"


def _encode_cursor(created_at: datetime, product_id: uuid.UUID) -> str:
    payload = json.dumps({"ts": created_at.isoformat(), "id": str(product_id)})
    return base64.urlsafe_b64encode(payload.encode("utf-8")).decode("ascii")


def _decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8")
        data = json.loads(raw)
        return datetime.fromisoformat(data["ts"]), uuid.UUID(data["id"])
    except Exception as exc:
        raise AppError(
            code="INVALID_CURSOR",
            message="Invalid pagination cursor",
            status_code=400,
        ) from exc


class CatalogService:
    """Catalog business rules + cache-aside reads (never caches live stock)."""

    def __init__(self, db: Session) -> None:
        self.repo = CatalogRepository(db)
        self.inventory = InventoryService(db)

    def list_categories(self) -> list[CategoryPublic]:
        try:
            cached = get_redis_client().get(CATEGORIES_CACHE_KEY)
            if isinstance(cached, str):
                raw_list = json.loads(cached)
                return [CategoryPublic.model_validate(item) for item in raw_list]
        except RedisError:
            logger.warning("redis_cache_read_failed", key=CATEGORIES_CACHE_KEY)

        categories = [CategoryPublic.model_validate(c) for c in self.repo.list_active_categories()]

        try:
            serialized = json.dumps([c.model_dump(mode="json") for c in categories])
            get_redis_client().setex(CATEGORIES_CACHE_KEY, CATEGORIES_CACHE_TTL_SEC, serialized)
        except RedisError:
            logger.warning("redis_cache_write_failed", key=CATEGORIES_CACHE_KEY)

        return categories

    def list_products(
        self,
        *,
        category_slug: str | None = None,
        cursor: str | None = None,
        limit: int = 20,
    ) -> ProductListResponse:
        category_ids: list[uuid.UUID] | None = None
        if category_slug:
            category = self.repo.get_active_category_by_slug(category_slug)
            if category is None:
                raise NotFoundError(f"Category '{category_slug}' not found")
            category_ids = self.repo.get_descendant_category_ids(category.id)

        cursor_ts: datetime | None = None
        cursor_id: uuid.UUID | None = None
        if cursor:
            cursor_ts, cursor_id = _decode_cursor(cursor)

        rows = self.repo.list_active_products(
            category_ids=category_ids,
            cursor_created_at=cursor_ts,
            cursor_id=cursor_id,
            limit=limit,
        )

        has_more = len(rows) > limit
        page_rows = rows[:limit]

        # Collect all active variant IDs for a single batched inventory lookup
        all_variant_ids = [v.id for p in page_rows for v in p.variants if v.is_active]
        availability_map = self.inventory.get_availability_map(all_variant_ids)

        items = [self._to_summary(product, availability_map) for product in page_rows]
        next_cursor = (
            _encode_cursor(page_rows[-1].created_at, page_rows[-1].id)
            if has_more and page_rows
            else None
        )
        return ProductListResponse(items=items, next_cursor=next_cursor)

    def get_product_by_slug(self, slug: str) -> ProductDetail:
        product = self.repo.get_active_product_by_slug(slug)
        if product is None:
            raise NotFoundError(f"Product '{slug}' not found")

        active_variants = [v for v in product.variants if v.is_active]
        availability_map = self.inventory.get_availability_map([v.id for v in active_variants])

        images = [
            ProductImagePublic(
                id=img.id,
                variant_id=img.variant_id,
                storage_key=img.storage_key,
                url=_resolve_image_url(img.storage_key),
                alt_text=img.alt_text,
                sort_order=img.sort_order,
                is_primary=img.is_primary,
            )
            for img in product.images
        ]

        variants = [
            ProductVariantPublic(
                id=v.id,
                sku=v.sku,
                name=v.name,
                options=v.options,
                price_cents=v.price_cents,
                compare_at_price_cents=v.compare_at_price_cents,
                currency=v.currency.strip(),
                available_stock=availability_map.get(v.id, 0),
                in_stock=availability_map.get(v.id, 0) > 0,
            )
            for v in active_variants
        ]

        return ProductDetail(
            id=product.id,
            name=product.name,
            slug=product.slug,
            brand=product.brand,
            description=product.description,
            attributes=product.attributes,
            category=CategoryPublic.model_validate(product.category),
            avg_rating=product.avg_rating,
            review_count=product.review_count,
            images=images,
            variants=variants,
        )

    def get_variants_info_map(self, variant_ids: list[uuid.UUID]) -> dict[uuid.UUID, VariantCartInfo]:
        """Service interface for Cart/Orders to read current prices without touching Catalog tables."""
        variants = self.repo.get_active_variants_by_ids(variant_ids)
        result: dict[uuid.UUID, VariantCartInfo] = {}
        for v in variants:
            product = v.product
            primary_img = next((img for img in product.images if img.is_primary), None)
            if primary_img is None and product.images:
                primary_img = product.images[0]
            result[v.id] = VariantCartInfo(
                variant_id=v.id,
                sku=v.sku,
                variant_name=v.name,
                product_id=product.id,
                product_name=product.name,
                product_slug=product.slug,
                price_cents=v.price_cents,
                compare_at_price_cents=v.compare_at_price_cents,
                currency=v.currency.strip(),
                image_url=_resolve_image_url(primary_img.storage_key) if primary_img else None,
            )
        return result

    @staticmethod
    def _to_summary(product: Product, availability_map: dict[uuid.UUID, int]) -> ProductSummary:
        active_variants = [v for v in product.variants if v.is_active]
        cheapest = min(active_variants, key=lambda v: v.price_cents, default=None)
        primary_img = next((img for img in product.images if img.is_primary), None)
        if primary_img is None and product.images:
            primary_img = product.images[0]

        any_in_stock = any(availability_map.get(v.id, 0) > 0 for v in active_variants)

        return ProductSummary(
            id=product.id,
            name=product.name,
            slug=product.slug,
            brand=product.brand,
            category_name=product.category.name,
            category_slug=product.category.slug,
            price_from_cents=cheapest.price_cents if cheapest else 0,
            compare_at_price_cents=cheapest.compare_at_price_cents if cheapest else None,
            currency=cheapest.currency.strip() if cheapest else "INR",
            primary_image_url=_resolve_image_url(primary_img.storage_key) if primary_img else None,
            avg_rating=product.avg_rating,
            review_count=product.review_count,
            in_stock=any_in_stock,
        )
