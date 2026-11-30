import contextlib
import json
import uuid
from dataclasses import dataclass

from redis.exceptions import RedisError
from sqlalchemy.orm import Session

from app.core.errors import AppError, ConflictError, NotFoundError
from app.core.logging import get_logger
from app.core.redis import get_redis_client
from app.modules.cart.repo import CartRepository
from app.modules.cart.schemas import CartItemPublic, CartPublic
from app.modules.catalog.service import CatalogService
from app.modules.inventory.service import InventoryService

logger = get_logger(__name__)

GUEST_CART_TTL_SEC = 30 * 24 * 60 * 60  # 30 days (ecommerce-system-design.md §8.4)
MAX_ITEM_QTY = 99


@dataclass(frozen=True)
class _RawLine:
    item_id: uuid.UUID
    variant_id: uuid.UUID
    quantity: int


class CartService:
    """Cart business rules: DB carts for users, Redis carts for guests, merge on login."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = CartRepository(db)
        self.catalog = CatalogService(db)
        self.inventory = InventoryService(db)

    @staticmethod
    def _guest_key(guest_cart_id: str) -> str:
        return f"cart:guest:{guest_cart_id}"

    def _load_guest_map(self, guest_cart_id: str | None) -> dict[uuid.UUID, int]:
        if not guest_cart_id:
            return {}
        try:
            raw = get_redis_client().get(self._guest_key(guest_cart_id))
            if not isinstance(raw, str):
                return {}
            data = json.loads(raw)
            return {uuid.UUID(k): int(v) for k, v in data.items() if int(v) > 0}
        except (RedisError, ValueError, TypeError):
            return {}

    def _save_guest_map(self, guest_cart_id: str, items: dict[uuid.UUID, int]) -> None:
        try:
            if not items:
                get_redis_client().delete(self._guest_key(guest_cart_id))
                return
            payload = json.dumps({str(vid): qty for vid, qty in items.items()})
            get_redis_client().setex(self._guest_key(guest_cart_id), GUEST_CART_TTL_SEC, payload)
        except RedisError as exc:
            raise AppError(
                code="GUEST_CART_UNAVAILABLE",
                message="Guest cart storage is temporarily unavailable; please sign in",
                status_code=503,
            ) from exc

    def _clear_guest_map(self, guest_cart_id: str) -> None:
        with contextlib.suppress(RedisError):
            get_redis_client().delete(self._guest_key(guest_cart_id))

    def _build_cart_view(self, mode: str, lines: list[_RawLine]) -> CartPublic:
        if not lines:
            return CartPublic(
                mode=mode,
                items=[],
                total_quantity=0,
                subtotal_cents=0,
                currency="INR",
            )

        variant_ids = [line.variant_id for line in lines]
        catalog_map = self.catalog.get_variants_info_map(variant_ids)
        availability_map = self.inventory.get_availability_map(variant_ids)

        public_items: list[CartItemPublic] = []
        subtotal = 0
        total_qty = 0
        currency = "INR"

        for line in lines:
            info = catalog_map.get(line.variant_id)
            if info is None:
                continue  # Variant was deactivated/removed
            available = availability_map.get(line.variant_id, 0)
            line_total = info.price_cents * line.quantity
            subtotal += line_total
            total_qty += line.quantity
            currency = info.currency
            public_items.append(
                CartItemPublic(
                    id=line.item_id,
                    variant_id=line.variant_id,
                    sku=info.sku,
                    product_name=info.product_name,
                    product_slug=info.product_slug,
                    variant_name=info.variant_name,
                    image_url=info.image_url,
                    unit_price_cents=info.price_cents,
                    compare_at_price_cents=info.compare_at_price_cents,
                    currency=info.currency,
                    quantity=line.quantity,
                    line_total_cents=line_total,
                    available_stock=available,
                    in_stock=available >= line.quantity,
                )
            )

        return CartPublic(
            mode=mode,
            items=public_items,
            total_quantity=total_qty,
            subtotal_cents=subtotal,
            currency=currency,
        )

    def _validate_variant_and_stock(self, variant_id: uuid.UUID, desired_qty: int) -> None:
        if desired_qty < 1 or desired_qty > MAX_ITEM_QTY:
            raise AppError(
                code="INVALID_QUANTITY",
                message=f"Quantity must be between 1 and {MAX_ITEM_QTY}",
                status_code=422,
            )

        catalog_map = self.catalog.get_variants_info_map([variant_id])
        if variant_id not in catalog_map:
            raise NotFoundError("Product variant not found or inactive")

        available = self.inventory.get_availability_map([variant_id]).get(variant_id, 0)
        if desired_qty > available:
            raise ConflictError(
                code="OUT_OF_STOCK",
                message="Insufficient stock available for this variant",
                details={"available": available, "requested": desired_qty},
            )

    def get_cart(self, *, user_id: uuid.UUID | None, guest_cart_id: str | None) -> CartPublic:
        if user_id is not None:
            cart = self.repo.get_cart_by_user(user_id)
            if cart is None:
                return self._build_cart_view("user", [])
            lines = [_RawLine(item_id=i.id, variant_id=i.variant_id, quantity=i.quantity) for i in cart.items]
            return self._build_cart_view("user", lines)

        guest_map = self._load_guest_map(guest_cart_id)
        lines = [_RawLine(item_id=vid, variant_id=vid, quantity=qty) for vid, qty in guest_map.items()]
        return self._build_cart_view("guest", lines)

    def add_item(
        self,
        *,
        user_id: uuid.UUID | None,
        guest_cart_id: str | None,
        variant_id: uuid.UUID,
        quantity: int,
    ) -> tuple[CartPublic, str | None]:
        if user_id is not None:
            cart = self.repo.get_or_create_cart(user_id)
            existing = self.repo.get_item(cart.id, variant_id)
            desired_qty = (existing.quantity if existing else 0) + quantity
            self._validate_variant_and_stock(variant_id, desired_qty)
            if existing:
                self.repo.set_item_quantity(existing, desired_qty)
            else:
                self.repo.upsert_item(cart.id, variant_id, quantity)
            self.db.commit()
            return self.get_cart(user_id=user_id, guest_cart_id=None), None

        active_guest_id = guest_cart_id or str(uuid.uuid4())
        guest_map = self._load_guest_map(active_guest_id)
        desired_qty = guest_map.get(variant_id, 0) + quantity
        self._validate_variant_and_stock(variant_id, desired_qty)
        guest_map[variant_id] = desired_qty
        self._save_guest_map(active_guest_id, guest_map)
        return self.get_cart(user_id=None, guest_cart_id=active_guest_id), active_guest_id

    def update_item(
        self,
        *,
        user_id: uuid.UUID | None,
        guest_cart_id: str | None,
        item_id: uuid.UUID,
        quantity: int,
    ) -> CartPublic:
        if user_id is not None:
            cart = self.repo.get_cart_by_user(user_id)
            if cart is None:
                raise NotFoundError("Cart item not found")
            item = self.repo.get_item(cart.id, item_id)
            if item is None:
                raise NotFoundError("Cart item not found")
            if quantity == 0:
                self.repo.delete_item(item)
            else:
                self._validate_variant_and_stock(item.variant_id, quantity)
                self.repo.set_item_quantity(item, quantity)
            self.db.commit()
            return self.get_cart(user_id=user_id, guest_cart_id=None)

        if not guest_cart_id:
            raise NotFoundError("Cart item not found")
        guest_map = self._load_guest_map(guest_cart_id)
        if item_id not in guest_map:
            raise NotFoundError("Cart item not found")
        if quantity == 0:
            guest_map.pop(item_id)
        else:
            self._validate_variant_and_stock(item_id, quantity)
            guest_map[item_id] = quantity
        self._save_guest_map(guest_cart_id, guest_map)
        return self.get_cart(user_id=None, guest_cart_id=guest_cart_id)

    def remove_item(
        self,
        *,
        user_id: uuid.UUID | None,
        guest_cart_id: str | None,
        item_id: uuid.UUID,
    ) -> CartPublic:
        return self.update_item(
            user_id=user_id,
            guest_cart_id=guest_cart_id,
            item_id=item_id,
            quantity=0,
        )

    def merge_guest_cart(self, *, user_id: uuid.UUID, guest_cart_id: str | None) -> CartPublic:
        """Merge Redis guest cart into the authenticated user's persistent DB cart."""
        if not guest_cart_id:
            return self.get_cart(user_id=user_id, guest_cart_id=None)

        guest_map = self._load_guest_map(guest_cart_id)
        if not guest_map:
            self._clear_guest_map(guest_cart_id)
            return self.get_cart(user_id=user_id, guest_cart_id=None)

        cart = self.repo.get_or_create_cart(user_id)
        variant_ids = list(guest_map.keys())
        catalog_map = self.catalog.get_variants_info_map(variant_ids)
        availability_map = self.inventory.get_availability_map(variant_ids)

        existing_by_variant = {item.variant_id: item for item in cart.items}

        for variant_id, guest_qty in guest_map.items():
            if variant_id not in catalog_map:
                continue
            available = availability_map.get(variant_id, 0)
            if available <= 0:
                continue
            current_qty = existing_by_variant[variant_id].quantity if variant_id in existing_by_variant else 0
            merged_qty = min(current_qty + guest_qty, MAX_ITEM_QTY, available)
            if merged_qty <= 0:
                continue
            if variant_id in existing_by_variant:
                self.repo.set_item_quantity(existing_by_variant[variant_id], merged_qty)
            else:
                self.repo.upsert_item(cart.id, variant_id, merged_qty)

        self.db.commit()
        self._clear_guest_map(guest_cart_id)
        return self.get_cart(user_id=user_id, guest_cart_id=None)

    def clear_user_cart_in_tx(self, user_id: uuid.UUID) -> None:
        """Clear a user's DB cart inside the caller's open checkout transaction (no commit)."""
        cart = self.repo.get_cart_by_user(user_id)
        if cart is not None:
            self.repo.clear_cart(cart.id)
