import base64
import hashlib
import json
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from redis.exceptions import RedisError
from sqlalchemy.orm import Session

from app.core.errors import AppError, NotFoundError
from app.core.logging import get_logger
from app.core.redis import get_redis_client
from app.modules.inventory.service import InventoryService
from app.modules.search.repo import SearchRepository
from app.modules.search.schemas import SearchHit, SearchResponse, SearchSuggestion

logger = get_logger(__name__)

SEARCH_CACHE_TTL_SEC = 60


def _resolve_image_url(storage_key: str | None) -> str | None:
    if not storage_key:
        return None
    if storage_key.startswith(("http://", "https://", "/")):
        return storage_key
    return f"/{storage_key}"


def _encode_cursor(sort_val: Any, product_id: uuid.UUID) -> str:
    val = sort_val.isoformat() if isinstance(sort_val, datetime) else float(sort_val)
    payload = json.dumps({"v": val, "id": str(product_id)})
    return base64.urlsafe_b64encode(payload.encode("utf-8")).decode("ascii")


def _decode_cursor(cursor: str) -> tuple[float | str, uuid.UUID]:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8")
        data = json.loads(raw)
        return data["v"], uuid.UUID(data["id"])
    except Exception as exc:
        raise AppError(
            code="INVALID_CURSOR",
            message="Invalid pagination cursor",
            status_code=400,
        ) from exc


class SearchService:
    """Full-text search, filters, sorting, suggestions, and short Redis caching (ADR-002)."""

    def __init__(self, db: Session) -> None:
        self.repo = SearchRepository(db)
        self.inventory = InventoryService(db)

    def search(
        self,
        *,
        q: str | None = None,
        category_slug: str | None = None,
        min_price: int | None = None,
        max_price: int | None = None,
        min_rating: Decimal | None = None,
        sort: str = "relevance",
        cursor: str | None = None,
        limit: int = 12,
    ) -> SearchResponse:
        if min_price is not None and max_price is not None and min_price > max_price:
            raise AppError(
                code="INVALID_PRICE_RANGE",
                message="min_price cannot exceed max_price",
                status_code=422,
            )

        clean_q = q.strip() if q else None
        effective_sort = "newest" if (sort == "relevance" and not clean_q) else sort

        cache_key = self._build_cache_key(
            q=clean_q,
            category_slug=category_slug,
            min_price=min_price,
            max_price=max_price,
            min_rating=min_rating,
            sort=effective_sort,
            cursor=cursor,
            limit=limit,
        )

        # Cache-aside for search query results (60s TTL, ADR-002); live stock checked fresh
        try:
            cached_raw = get_redis_client().get(cache_key)
            if isinstance(cached_raw, str):
                return SearchResponse.model_validate_json(cached_raw)
        except RedisError:
            logger.warning("search_cache_read_failed")

        category_ids: list[uuid.UUID] | None = None
        if category_slug:
            category_ids = self.repo.get_category_descendant_ids(category_slug)
            if category_ids is None:
                raise NotFoundError(f"Category '{category_slug}' not found")

        cursor_val: float | str | None = None
        cursor_id: uuid.UUID | None = None
        if cursor:
            cursor_val, cursor_id = _decode_cursor(cursor)

        rows = self.repo.search_products(
            q=clean_q,
            category_ids=category_ids,
            min_price=min_price,
            max_price=max_price,
            min_rating=min_rating,
            sort=effective_sort,
            cursor_sort_val=cursor_val,
            cursor_id=cursor_id,
            limit=limit,
        )

        has_more = len(rows) > limit
        page_rows = rows[:limit]

        all_variant_ids = [vid for row in page_rows for vid in row["variant_ids"]]
        availability_map = self.inventory.get_availability_map(all_variant_ids)

        items = [
            SearchHit(
                id=row["id"],
                name=row["name"],
                slug=row["slug"],
                brand=row["brand"],
                category_name=row["category_name"],
                category_slug=row["category_slug"],
                price_from_cents=row["price_from_cents"],
                compare_at_price_cents=row["compare_at_price_cents"],
                currency=row["currency"],
                primary_image_url=_resolve_image_url(row["primary_image_key"]),
                avg_rating=row["avg_rating"],
                review_count=row["review_count"],
                in_stock=any(availability_map.get(vid, 0) > 0 for vid in row["variant_ids"]),
            )
            for row in page_rows
        ]

        next_cursor = (
            _encode_cursor(page_rows[-1]["sort_key"], page_rows[-1]["id"])
            if has_more and page_rows
            else None
        )
        response = SearchResponse(items=items, next_cursor=next_cursor, query=clean_q)

        try:
            get_redis_client().setex(cache_key, SEARCH_CACHE_TTL_SEC, response.model_dump_json())
        except RedisError:
            logger.warning("search_cache_write_failed")

        return response

    def suggest(self, q: str, limit: int = 5) -> list[SearchSuggestion]:
        rows = self.repo.suggest_products(q=q, limit=limit)
        return [
            SearchSuggestion(
                name=row["name"],
                slug=row["slug"],
                category_name=row["category_name"],
                price_from_cents=row["price_from_cents"],
                currency=row["currency"],
                primary_image_url=_resolve_image_url(row["primary_image_key"]),
            )
            for row in rows
        ]

    @staticmethod
    def _build_cache_key(**kwargs: Any) -> str:
        serialized = json.dumps(kwargs, sort_keys=True, default=str)
        digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()[:24]
        return f"search:q:v1:{digest}"
