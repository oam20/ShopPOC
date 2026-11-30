import uuid

from sqlalchemy import delete, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, selectinload

from app.modules.cart.models import Cart, CartItem


class CartRepository:
    """Database access for persistent user carts (`carts` and `cart_items`)."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_cart_by_user(self, user_id: uuid.UUID) -> Cart | None:
        stmt = select(Cart).options(selectinload(Cart.items)).where(Cart.user_id == user_id)
        return self.db.scalar(stmt)

    def get_or_create_cart(self, user_id: uuid.UUID) -> Cart:
        cart = self.get_cart_by_user(user_id)
        if cart is None:
            cart = Cart(user_id=user_id)
            self.db.add(cart)
            self.db.flush()
        return cart

    def get_item(self, cart_id: uuid.UUID, item_or_variant_id: uuid.UUID) -> CartItem | None:
        stmt = select(CartItem).where(
            CartItem.cart_id == cart_id,
            or_(CartItem.id == item_or_variant_id, CartItem.variant_id == item_or_variant_id),
        )
        return self.db.scalar(stmt)

    def upsert_item(self, cart_id: uuid.UUID, variant_id: uuid.UUID, add_qty: int) -> None:
        stmt = (
            pg_insert(CartItem)
            .values(cart_id=cart_id, variant_id=variant_id, quantity=add_qty)
            .on_conflict_do_update(
                constraint="uq_cart_items_cart_variant",
                set_={"quantity": CartItem.quantity + add_qty},
            )
        )
        # Clamp quantity to 99 in a follow-up check if needed; caller enforces max 99
        self.db.execute(stmt)
        self.db.flush()

    def set_item_quantity(self, item: CartItem, quantity: int) -> None:
        item.quantity = quantity
        self.db.flush()

    def delete_item(self, item: CartItem) -> None:
        self.db.delete(item)
        self.db.flush()

    def delete_items_by_variants(self, cart_id: uuid.UUID, variant_ids: list[uuid.UUID]) -> None:
        if not variant_ids:
            return
        stmt = delete(CartItem).where(
            CartItem.cart_id == cart_id,
            CartItem.variant_id.in_(variant_ids),
        )
        self.db.execute(stmt)

    def clear_cart(self, cart_id: uuid.UUID) -> None:
        stmt = delete(CartItem).where(CartItem.cart_id == cart_id)
        self.db.execute(stmt)
