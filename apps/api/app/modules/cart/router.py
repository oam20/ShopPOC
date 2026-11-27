import uuid

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.core.security import sign_cookie_value, verify_signed_cookie_value
from app.modules.auth.deps import get_current_user_id, get_optional_user_id
from app.modules.cart.schemas import AddCartItemRequest, CartPublic, UpdateCartItemRequest
from app.modules.cart.service import GUEST_CART_TTL_SEC, CartService

router = APIRouter(prefix="/cart", tags=["cart"])

GUEST_CART_COOKIE_NAME = "guest_cart_id"


def _read_guest_cart_id(request: Request) -> str | None:
    return verify_signed_cookie_value(request.cookies.get(GUEST_CART_COOKIE_NAME))


def _set_guest_cart_cookie(response: Response, guest_cart_id: str) -> None:
    settings = get_settings()
    response.set_cookie(
        key=GUEST_CART_COOKIE_NAME,
        value=sign_cookie_value(guest_cart_id),
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        domain=settings.cookie_domain,
        path="/",
        max_age=GUEST_CART_TTL_SEC,
    )


@router.get("", response_model=CartPublic)
def get_cart(
    request: Request,
    user_id: uuid.UUID | None = Depends(get_optional_user_id),
    db: Session = Depends(get_db),
) -> CartPublic:
    return CartService(db).get_cart(
        user_id=user_id,
        guest_cart_id=_read_guest_cart_id(request),
    )


@router.post("/items", response_model=CartPublic)
def add_cart_item(
    payload: AddCartItemRequest,
    request: Request,
    response: Response,
    user_id: uuid.UUID | None = Depends(get_optional_user_id),
    db: Session = Depends(get_db),
) -> CartPublic:
    cart, assigned_guest_id = CartService(db).add_item(
        user_id=user_id,
        guest_cart_id=_read_guest_cart_id(request),
        variant_id=payload.variant_id,
        quantity=payload.quantity,
    )
    if assigned_guest_id:
        _set_guest_cart_cookie(response, assigned_guest_id)
    return cart


@router.patch("/items/{item_id}", response_model=CartPublic)
def update_cart_item(
    item_id: uuid.UUID,
    payload: UpdateCartItemRequest,
    request: Request,
    user_id: uuid.UUID | None = Depends(get_optional_user_id),
    db: Session = Depends(get_db),
) -> CartPublic:
    return CartService(db).update_item(
        user_id=user_id,
        guest_cart_id=_read_guest_cart_id(request),
        item_id=item_id,
        quantity=payload.quantity,
    )


@router.delete("/items/{item_id}", response_model=CartPublic)
def delete_cart_item(
    item_id: uuid.UUID,
    request: Request,
    user_id: uuid.UUID | None = Depends(get_optional_user_id),
    db: Session = Depends(get_db),
) -> CartPublic:
    return CartService(db).remove_item(
        user_id=user_id,
        guest_cart_id=_read_guest_cart_id(request),
        item_id=item_id,
    )


@router.post("/merge", response_model=CartPublic)
def merge_guest_cart(
    request: Request,
    response: Response,
    user_id: uuid.UUID = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> CartPublic:
    settings = get_settings()
    cart = CartService(db).merge_guest_cart(
        user_id=user_id,
        guest_cart_id=_read_guest_cart_id(request),
    )
    response.delete_cookie(key=GUEST_CART_COOKIE_NAME, path="/", domain=settings.cookie_domain)
    return cart
