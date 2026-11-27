import uuid
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict


class CategoryPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    parent_id: uuid.UUID | None
    name: str
    slug: str
    description: str | None
    sort_order: int


class ProductImagePublic(BaseModel):
    id: uuid.UUID
    variant_id: uuid.UUID | None
    storage_key: str
    url: str
    alt_text: str | None
    sort_order: int
    is_primary: bool


class ProductVariantPublic(BaseModel):
    id: uuid.UUID
    sku: str
    name: str | None
    options: dict[str, Any]
    price_cents: int
    compare_at_price_cents: int | None
    currency: str
    available_stock: int
    in_stock: bool


class ProductSummary(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    brand: str | None
    category_name: str
    category_slug: str
    price_from_cents: int
    compare_at_price_cents: int | None
    currency: str
    primary_image_url: str | None
    avg_rating: Decimal
    review_count: int
    in_stock: bool


class ProductListResponse(BaseModel):
    items: list[ProductSummary]
    next_cursor: str | None


class ProductDetail(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    brand: str | None
    description: str | None
    attributes: dict[str, Any]
    category: CategoryPublic
    avg_rating: Decimal
    review_count: int
    images: list[ProductImagePublic]
    variants: list[ProductVariantPublic]
