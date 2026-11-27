from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.modules.search.schemas import SearchResponse, SearchSuggestion, SortOption
from app.modules.search.service import SearchService

router = APIRouter(prefix="/search", tags=["search"])


@router.get("", response_model=SearchResponse)
def search_products(
    q: str | None = Query(default=None, max_length=120),
    category: str | None = Query(default=None),
    min_price: int | None = Query(default=None, ge=0),
    max_price: int | None = Query(default=None, ge=0),
    min_rating: Decimal | None = Query(default=None, ge=0, le=5),
    sort: SortOption = Query(default="relevance"),
    cursor: str | None = Query(default=None),
    limit: int = Query(default=12, ge=1, le=50),
    db: Session = Depends(get_db),
) -> SearchResponse:
    return SearchService(db).search(
        q=q,
        category_slug=category,
        min_price=min_price,
        max_price=max_price,
        min_rating=min_rating,
        sort=sort,
        cursor=cursor,
        limit=limit,
    )


@router.get("/suggest", response_model=list[SearchSuggestion])
def suggest_products(
    q: str = Query(min_length=1, max_length=80),
    limit: int = Query(default=5, ge=1, le=10),
    db: Session = Depends(get_db),
) -> list[SearchSuggestion]:
    return SearchService(db).suggest(q=q, limit=limit)
