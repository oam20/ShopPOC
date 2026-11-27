from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.modules.catalog.schemas import CategoryPublic, ProductDetail, ProductListResponse
from app.modules.catalog.service import CatalogService

router = APIRouter(tags=["catalog"])


@router.get("/categories", response_model=list[CategoryPublic])
def list_categories(db: Session = Depends(get_db)) -> list[CategoryPublic]:
    return CatalogService(db).list_categories()


@router.get("/categories/{slug}/products", response_model=ProductListResponse)
def list_category_products(
    slug: str,
    cursor: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=50),
    db: Session = Depends(get_db),
) -> ProductListResponse:
    return CatalogService(db).list_products(category_slug=slug, cursor=cursor, limit=limit)


@router.get("/products", response_model=ProductListResponse)
def list_products(
    category: str | None = Query(default=None),
    cursor: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=50),
    db: Session = Depends(get_db),
) -> ProductListResponse:
    return CatalogService(db).list_products(category_slug=category, cursor=cursor, limit=limit)


@router.get("/products/{slug}", response_model=ProductDetail)
def get_product(slug: str, db: Session = Depends(get_db)) -> ProductDetail:
    return CatalogService(db).get_product_by_slug(slug)
