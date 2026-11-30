import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session, selectinload

from app.core.idempotency import IdempotencyKey
from app.modules.orders.models import Order, OrderItem, OrderStatusHistory


class OrdersRepository:
    """Database access for Orders module (orders, items, history, addresses, shipments)."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def next_order_number(self) -> str:
        row: str = self.db.execute(
            text(
                "SELECT 'ORD-' || to_char(now() AT TIME ZONE 'UTC', 'YYYY') "
                "|| '-' || lpad(nextval('order_number_seq')::text, 6, '0');"
            )
        ).scalar_one()
        return row

    def create_order(
        self,
        *,
        order_number: str,
        user_id: uuid.UUID,
        currency: str,
        subtotal_cents: int,
        shipping_cents: int,
        tax_cents: int,
        total_cents: int,
        shipping_address: dict[str, Any],
        customer_email: str,
    ) -> Order:
        order = Order(
            order_number=order_number,
            user_id=user_id,
            status="pending_payment",
            currency=currency,
            subtotal_cents=subtotal_cents,
            discount_cents=0,
            shipping_cents=shipping_cents,
            tax_cents=tax_cents,
            total_cents=total_cents,
            shipping_address=shipping_address,
            customer_email=customer_email,
        )
        self.db.add(order)
        self.db.flush()
        return order

    def add_order_item(
        self,
        *,
        order_id: uuid.UUID,
        variant_id: uuid.UUID,
        product_name: str,
        variant_name: str | None,
        sku: str,
        unit_price_cents: int,
        quantity: int,
        line_total_cents: int,
    ) -> OrderItem:
        item = OrderItem(
            order_id=order_id,
            variant_id=variant_id,
            product_name=product_name,
            variant_name=variant_name,
            sku=sku,
            unit_price_cents=unit_price_cents,
            quantity=quantity,
            line_total_cents=line_total_cents,
        )
        self.db.add(item)
        return item

    def add_status_history(
        self,
        *,
        order_id: uuid.UUID,
        from_status: str | None,
        to_status: str,
        changed_by: uuid.UUID | None,
        reason: str | None,
    ) -> OrderStatusHistory:
        row = OrderStatusHistory(
            order_id=order_id,
            from_status=from_status,
            to_status=to_status,
            changed_by=changed_by,
            reason=reason,
        )
        self.db.add(row)
        return row

    def get_order_by_id(self, order_id: uuid.UUID, *, for_update: bool = False) -> Order | None:
        stmt = (
            select(Order)
            .options(selectinload(Order.items), selectinload(Order.history))
            .where(Order.id == order_id)
        )
        if for_update:
            stmt = stmt.with_for_update()
        return self.db.scalar(stmt)

    def list_orders_for_user(self, user_id: uuid.UUID, limit: int = 20) -> list[Order]:
        stmt = (
            select(Order)
            .where(Order.user_id == user_id)
            .order_by(Order.created_at.desc())
            .limit(limit)
        )
        return list(self.db.scalars(stmt).all())

    def get_idempotency_record(
        self,
        *,
        user_id: uuid.UUID,
        endpoint: str,
        key: str,
        for_update: bool = False,
    ) -> IdempotencyKey | None:
        stmt = select(IdempotencyKey).where(
            IdempotencyKey.user_id == user_id,
            IdempotencyKey.endpoint == endpoint,
            IdempotencyKey.key == key,
        )
        if for_update:
            stmt = stmt.with_for_update()
        return self.db.scalar(stmt)

    def save_idempotency_record(
        self,
        *,
        user_id: uuid.UUID,
        endpoint: str,
        key: str,
        request_hash: str,
        response_status: int,
        response_body: dict[str, Any],
        expires_at: datetime,
    ) -> IdempotencyKey:
        row = IdempotencyKey(
            user_id=user_id,
            endpoint=endpoint,
            key=key,
            request_hash=request_hash,
            response_status=response_status,
            response_body=response_body,
            expires_at=expires_at,
        )
        self.db.add(row)
        self.db.flush()
        return row
