import uuid
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel

SortOption = Literal["relevance", "newest", "price_asc", "price_desc", "rating"]


class SearchHit(BaseModel):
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


class SearchResponse(BaseModel):
    items: list[SearchHit]
    next_cursor: str | None
    query: str | None


class SearchSuggestion(BaseModel):
    name: str
    slug: str
    category_name: str
    price_from_cents: int
    currency: str
    primary_image_url: str | None
