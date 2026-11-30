import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CHAR, BigInteger, Boolean, DateTime, ForeignKey, Integer, Text, func
from sqlalchemy.dialects.postgresql import CITEXT, ENUM, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base

address_type_enum = ENUM("shipping", "billing", name="address_type", create_type=False)
order_status_enum = ENUM(
    "pending_payment",
    "paid",
    "processing",
    "shipped",
    "delivered",
    "cancelled",
    "expired",
    "refund_requested",
    "refunded",
    name="order_status",
    create_type=False,
)
shipment_status_enum = ENUM(
    "preparing",
    "shipped",
    "delivered",
    "returned",
    name="shipment_status",
    create_type=False,
)


class Address(Base):
    __tablename__ = "addresses"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    type: Mapped[str] = mapped_column(address_type_enum, nullable=False, server_default="shipping")
    full_name: Mapped[str] = mapped_column(Text(), nullable=False)
    phone: Mapped[str] = mapped_column(Text(), nullable=False)
    line1: Mapped[str] = mapped_column(Text(), nullable=False)
    line2: Mapped[str | None] = mapped_column(Text(), nullable=True)
    city: Mapped[str] = mapped_column(Text(), nullable=False)
    state: Mapped[str] = mapped_column(Text(), nullable=False)
    postal_code: Mapped[str] = mapped_column(Text(), nullable=False)
    country: Mapped[str] = mapped_column(CHAR(2), nullable=False, server_default="IN")
    is_default: Mapped[bool] = mapped_column(Boolean(), nullable=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    )
    order_number: Mapped[str] = mapped_column(Text(), nullable=False, unique=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        order_status_enum,
        nullable=False,
        server_default="pending_payment",
    )
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False, server_default="INR")
    subtotal_cents: Mapped[int] = mapped_column(Integer(), nullable=False)
    discount_cents: Mapped[int] = mapped_column(Integer(), nullable=False, server_default="0")
    shipping_cents: Mapped[int] = mapped_column(Integer(), nullable=False, server_default="0")
    tax_cents: Mapped[int] = mapped_column(Integer(), nullable=False, server_default="0")
    total_cents: Mapped[int] = mapped_column(Integer(), nullable=False)
    shipping_address: Mapped[dict[str, Any]] = mapped_column(JSONB(), nullable=False)
    billing_address: Mapped[dict[str, Any] | None] = mapped_column(JSONB(), nullable=True)
    customer_email: Mapped[str] = mapped_column(CITEXT(), nullable=False)
    placed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    items: Mapped[list["OrderItem"]] = relationship(back_populates="order")
    history: Mapped[list["OrderStatusHistory"]] = relationship(
        back_populates="order",
        order_by="OrderStatusHistory.created_at",
    )
    shipments: Mapped[list["Shipment"]] = relationship(back_populates="order")


class OrderItem(Base):
    __tablename__ = "order_items"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("orders.id", ondelete="RESTRICT"),
        nullable=False,
    )
    variant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("product_variants.id", ondelete="RESTRICT"),
        nullable=False,
    )
    product_name: Mapped[str] = mapped_column(Text(), nullable=False)
    variant_name: Mapped[str | None] = mapped_column(Text(), nullable=True)
    sku: Mapped[str] = mapped_column(Text(), nullable=False)
    unit_price_cents: Mapped[int] = mapped_column(Integer(), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer(), nullable=False)
    line_total_cents: Mapped[int] = mapped_column(Integer(), nullable=False)

    order: Mapped[Order] = relationship(back_populates="items")


class OrderStatusHistory(Base):
    __tablename__ = "order_status_history"

    id: Mapped[int] = mapped_column(BigInteger(), primary_key=True, autoincrement=True)
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("orders.id", ondelete="RESTRICT"),
        nullable=False,
    )
    from_status: Mapped[str | None] = mapped_column(order_status_enum, nullable=True)
    to_status: Mapped[str] = mapped_column(order_status_enum, nullable=False)
    changed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reason: Mapped[str | None] = mapped_column(Text(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    order: Mapped[Order] = relationship(back_populates="history")


class Shipment(Base):
    __tablename__ = "shipments"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("orders.id", ondelete="RESTRICT"),
        nullable=False,
    )
    carrier: Mapped[str | None] = mapped_column(Text(), nullable=True)
    tracking_number: Mapped[str | None] = mapped_column(Text(), nullable=True)
    status: Mapped[str] = mapped_column(
        shipment_status_enum,
        nullable=False,
        server_default="preparing",
    )
    shipped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    order: Mapped[Order] = relationship(back_populates="shipments")
