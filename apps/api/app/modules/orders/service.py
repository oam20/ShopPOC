import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, ConflictError, ForbiddenError, NotFoundError
from app.core.events import emit_event
from app.core.logging import get_logger
from app.modules.cart.service import CartService
from app.modules.catalog.service import CatalogService
from app.modules.inventory.service import InventoryService
from app.modules.orders.models import Order
from app.modules.orders.repo import OrdersRepository
from app.modules.orders.schemas import CheckoutResponse, OrderDetail, OrderSummary, ShippingAddressInput

logger = get_logger(__name__)

# Valid order state machine transitions (ecommerce-system-design.md §8.2)
VALID_TRANSITIONS: dict[str, set[str]] = {
    "pending_payment": {"paid", "expired", "cancelled"},
    "paid": {"processing", "cancelled", "refund_requested", "refunded"},
    "processing": {"shipped", "cancelled", "refunded"},
    "shipped": {"delivered"},
    "delivered": {"refund_requested"},
    "refund_requested": {"refunded"},
    "cancelled": set(),
    "expired": set(),
    "refunded": set(),
}

FREE_SHIPPING_THRESHOLD_CENTS = 199900  # ₹1,999
FLAT_SHIPPING_CENTS = 9900  # ₹99


@dataclass(frozen=True)
class PaymentOutcomeResult:
    action: str  # "paid" | "already_paid" | "cancelled_needs_refund" | "ignored"
    order_id: uuid.UUID
    order_status: str


class OrderService:
    """Orders orchestration: checkout, stock reservation, state machine, history, and outbox."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = OrdersRepository(db)
        self.cart = CartService(db)
        self.catalog = CatalogService(db)
        self.inventory = InventoryService(db)

    def transition(
        self,
        order: Order,
        to_status: str,
        *,
        changed_by: uuid.UUID | None = None,
        reason: str | None = None,
    ) -> Order:
        """Validate and apply an order status change, writing append-only audit history."""
        allowed = VALID_TRANSITIONS.get(order.status, set())
        if to_status not in allowed:
            raise ConflictError(
                code="INVALID_ORDER_TRANSITION",
                message=f"Cannot transition order from '{order.status}' to '{to_status}'",
                details={"from_status": order.status, "to_status": to_status},
            )

        from_status = order.status
        now = datetime.now(UTC)
        order.status = to_status
        if to_status == "paid" and order.placed_at is None:
            order.placed_at = now
        if to_status == "cancelled" and order.cancelled_at is None:
            order.cancelled_at = now

        self.repo.add_status_history(
            order_id=order.id,
            from_status=from_status,
            to_status=to_status,
            changed_by=changed_by,
            reason=reason,
        )
        return order

    def checkout(
        self,
        *,
        user_id: uuid.UUID,
        user_email: str,
        idempotency_key: str,
        shipping_address: ShippingAddressInput,
    ) -> tuple[int, CheckoutResponse]:
        """Create a PENDING_PAYMENT order, reserve inventory atomically, and emit OrderCreated."""
        clean_key = idempotency_key.strip()
        if not clean_key:
            raise AppError(
                code="IDEMPOTENCY_KEY_REQUIRED",
                message="Idempotency-Key header is required",
                status_code=400,
            )

        endpoint = "POST /api/v1/checkout"
        address_dict = shipping_address.model_dump()
        request_hash = hashlib.sha256(
            json.dumps(address_dict, sort_keys=True).encode("utf-8")
        ).hexdigest()

        # 1. Check idempotency key (replay previous response on retry/double-click)
        existing_idem = self.repo.get_idempotency_record(
            user_id=user_id,
            endpoint=endpoint,
            key=clean_key,
            for_update=True,
        )
        if existing_idem is not None:
            if existing_idem.request_hash != request_hash:
                raise AppError(
                    code="IDEMPOTENCY_CONFLICT",
                    message="Idempotency-Key already used with a different request payload",
                    status_code=422,
                )
            if existing_idem.response_body is not None and existing_idem.response_status is not None:
                return existing_idem.response_status, CheckoutResponse.model_validate(
                    existing_idem.response_body
                )

        # 2. Read user's persistent cart and re-verify prices/active variants from Catalog
        cart_view = self.cart.get_cart(user_id=user_id, guest_cart_id=None)
        if not cart_view.items:
            raise AppError(code="EMPTY_CART", message="Your cart is empty", status_code=400)

        variant_ids = [item.variant_id for item in cart_view.items]
        catalog_map = self.catalog.get_variants_info_map(variant_ids)

        subtotal_cents = 0
        currency = "INR"
        order_lines: list[tuple[uuid.UUID, int, str, str | None, str, int]] = []
        for item in cart_view.items:
            info = catalog_map.get(item.variant_id)
            if info is None:
                raise AppError(
                    code="VARIANT_UNAVAILABLE",
                    message=f"Variant {item.sku} is no longer available",
                    status_code=409,
                )
            subtotal_cents += info.price_cents * item.quantity
            currency = info.currency
            order_lines.append(
                (
                    info.variant_id,
                    item.quantity,
                    info.product_name,
                    info.variant_name,
                    info.sku,
                    info.price_cents,
                )
            )

        shipping_cents = 0 if subtotal_cents >= FREE_SHIPPING_THRESHOLD_CENTS else FLAT_SHIPPING_CENTS
        tax_cents = 0
        total_cents = subtotal_cents + shipping_cents + tax_cents

        # 3. Create order, snapshots, reserve inventory, clear cart, emit outbox — ONE transaction
        settings = get_settings()
        expires_at = datetime.now(UTC) + timedelta(minutes=settings.reservation_ttl_min)
        order_number = self.repo.next_order_number()

        order = self.repo.create_order(
            order_number=order_number,
            user_id=user_id,
            currency=currency,
            subtotal_cents=subtotal_cents,
            shipping_cents=shipping_cents,
            tax_cents=tax_cents,
            total_cents=total_cents,
            shipping_address=address_dict,
            customer_email=user_email,
        )

        for variant_id, qty, product_name, variant_name, sku, unit_price in order_lines:
            self.repo.add_order_item(
                order_id=order.id,
                variant_id=variant_id,
                product_name=product_name,
                variant_name=variant_name,
                sku=sku,
                unit_price_cents=unit_price,
                quantity=qty,
                line_total_cents=unit_price * qty,
            )

        self.repo.add_status_history(
            order_id=order.id,
            from_status=None,
            to_status="pending_payment",
            changed_by=user_id,
            reason="checkout_started",
        )

        # Atomic reservation (sorted by variant_id internally; raises 409 OUT_OF_STOCK on race loss)
        self.inventory.reserve_items(
            order_id=order.id,
            items=[(vid, qty) for vid, qty, *_ in order_lines],
            expires_at=expires_at,
        )

        self.cart.clear_user_cart_in_tx(user_id)

        emit_event(
            self.db,
            aggregate_type="order",
            aggregate_id=order.id,
            event_type="OrderCreated",
            payload={
                "order_id": str(order.id),
                "order_number": order.order_number,
                "user_id": str(user_id),
                "total_cents": total_cents,
                "currency": currency,
            },
        )

        self.db.flush()
        loaded = self.repo.get_order_by_id(order.id)
        assert loaded is not None
        response_obj = CheckoutResponse(order=OrderDetail.model_validate(loaded))

        self.repo.save_idempotency_record(
            user_id=user_id,
            endpoint=endpoint,
            key=clean_key,
            request_hash=request_hash,
            response_status=201,
            response_body=response_obj.model_dump(mode="json"),
            expires_at=datetime.now(UTC) + timedelta(hours=24),
        )
        self.db.commit()
        return 201, response_obj

    def attach_payment_to_idempotency(
        self,
        *,
        user_id: uuid.UUID,
        idempotency_key: str,
        response_obj: CheckoutResponse,
    ) -> None:
        """Persist PaymentIntent metadata on the idempotency record after Stripe intent creation."""
        record = self.repo.get_idempotency_record(
            user_id=user_id,
            endpoint="POST /api/v1/checkout",
            key=idempotency_key.strip(),
            for_update=True,
        )
        if record is not None:
            record.response_body = response_obj.model_dump(mode="json")
            self.db.commit()

    def list_orders(self, user_id: uuid.UUID) -> list[OrderSummary]:
        rows = self.repo.list_orders_for_user(user_id)
        return [OrderSummary.model_validate(o) for o in rows]

    def get_order(
        self,
        order_id: uuid.UUID,
        *,
        user_id: uuid.UUID,
        is_admin: bool = False,
    ) -> OrderDetail:
        order = self.repo.get_order_by_id(order_id)
        if order is None:
            raise NotFoundError("Order not found")
        if not is_admin and order.user_id != user_id:
            raise ForbiddenError("You do not have access to this order")
        return OrderDetail.model_validate(order)

    def cancel_order(self, order_id: uuid.UUID, *, user_id: uuid.UUID) -> OrderDetail:
        order = self.repo.get_order_by_id(order_id, for_update=True)
        if order is None:
            raise NotFoundError("Order not found")
        if order.user_id != user_id:
            raise ForbiddenError("You do not have access to this order")
        if order.status != "pending_payment":
            raise ConflictError(
                code="CANNOT_CANCEL",
                message="Only pending_payment orders can be cancelled directly",
                details={"status": order.status},
            )

        self.transition(order, "cancelled", changed_by=user_id, reason="customer_cancelled")
        self.inventory.release_order_reservations(order.id, new_status="released")
        emit_event(
            self.db,
            aggregate_type="order",
            aggregate_id=order.id,
            event_type="OrderCancelled",
            payload={"order_id": str(order.id), "order_number": order.order_number},
        )
        self.db.commit()
        refreshed = self.repo.get_order_by_id(order.id)
        assert refreshed is not None
        return OrderDetail.model_validate(refreshed)

    def mark_paid(
        self,
        *,
        order_id: uuid.UUID,
        paid_amount_cents: int,
        paid_currency: str,
        reason: str = "payment_succeeded",
    ) -> PaymentOutcomeResult:
        """Handle verified payment success webhook: commit stock or handle expired holds (ADR-003/004)."""
        order = self.repo.get_order_by_id(order_id, for_update=True)
        if order is None:
            raise NotFoundError("Order not found")

        if order.status in {"paid", "processing", "shipped", "delivered"}:
            return PaymentOutcomeResult(
                action="already_paid",
                order_id=order.id,
                order_status=order.status,
            )

        if paid_amount_cents != order.total_cents or paid_currency.upper() != order.currency.strip().upper():
            logger.error(
                "payment_amount_mismatch",
                order_id=str(order.id),
                expected_cents=order.total_cents,
                paid_cents=paid_amount_cents,
            )
            return PaymentOutcomeResult(
                action="ignored",
                order_id=order.id,
                order_status=order.status,
            )

        if order.status == "expired":
            # ADR-003: payment arrived after expiry -> try re-reserve, else cancel & auto-refund
            item_pairs = [(item.variant_id, item.quantity) for item in order.items]
            if self.inventory.try_re_reserve_and_commit(order_id=order.id, items=item_pairs):
                order.status = "paid"
                order.placed_at = datetime.now(UTC)
                self.repo.add_status_history(
                    order_id=order.id,
                    from_status="expired",
                    to_status="paid",
                    changed_by=None,
                    reason="late_payment_re_reserved",
                )
                emit_event(
                    self.db,
                    aggregate_type="order",
                    aggregate_id=order.id,
                    event_type="OrderPaid",
                    payload={"order_id": str(order.id), "order_number": order.order_number},
                )
                self.db.commit()
                return PaymentOutcomeResult(action="paid", order_id=order.id, order_status="paid")

            order.status = "cancelled"
            order.cancelled_at = datetime.now(UTC)
            self.repo.add_status_history(
                order_id=order.id,
                from_status="expired",
                to_status="cancelled",
                changed_by=None,
                reason="late_payment_out_of_stock_auto_refund",
            )
            emit_event(
                self.db,
                aggregate_type="order",
                aggregate_id=order.id,
                event_type="OrderCancelled",
                payload={"order_id": str(order.id), "reason": "late_payment_out_of_stock"},
            )
            self.db.commit()
            return PaymentOutcomeResult(
                action="cancelled_needs_refund",
                order_id=order.id,
                order_status="cancelled",
            )

        if order.status != "pending_payment":
            logger.info("ignoring_payment_succeeded_in_status", order_id=str(order.id), status=order.status)
            return PaymentOutcomeResult(action="ignored", order_id=order.id, order_status=order.status)

        self.transition(order, "paid", changed_by=None, reason=reason)
        self.inventory.commit_order_reservations(order.id)
        emit_event(
            self.db,
            aggregate_type="order",
            aggregate_id=order.id,
            event_type="OrderPaid",
            payload={
                "order_id": str(order.id),
                "order_number": order.order_number,
                "user_id": str(order.user_id),
                "customer_email": order.customer_email,
                "total_cents": order.total_cents,
                "currency": order.currency.strip(),
            },
        )
        self.db.commit()
        return PaymentOutcomeResult(action="paid", order_id=order.id, order_status="paid")

    def mark_payment_failed(self, *, order_id: uuid.UUID, reason: str = "payment_failed") -> None:
        order = self.repo.get_order_by_id(order_id, for_update=True)
        if order is None or order.status != "pending_payment":
            return
        self.transition(order, "cancelled", changed_by=None, reason=reason)
        self.inventory.release_order_reservations(order.id, new_status="released")
        emit_event(
            self.db,
            aggregate_type="order",
            aggregate_id=order.id,
            event_type="OrderCancelled",
            payload={"order_id": str(order.id), "reason": reason},
        )
        self.db.commit()

    def mark_refunded(self, *, order_id: uuid.UUID, reason: str = "charge_refunded") -> None:
        order = self.repo.get_order_by_id(order_id, for_update=True)
        if order is None:
            return
        if order.status in {"paid", "processing", "refund_requested"}:
            self.transition(order, "refunded", changed_by=None, reason=reason)
            emit_event(
                self.db,
                aggregate_type="order",
                aggregate_id=order.id,
                event_type="OrderRefunded",
                payload={"order_id": str(order.id), "order_number": order.order_number},
            )
            self.db.commit()
