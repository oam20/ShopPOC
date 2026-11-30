import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ShippingAddressInput(BaseModel):
    full_name: str = Field(min_length=1, max_length=120)
    phone: str = Field(min_length=6, max_length=30)
    line1: str = Field(min_length=2, max_length=200)
    line2: str | None = Field(default=None, max_length=200)
    city: str = Field(min_length=1, max_length=100)
    state: str = Field(min_length=1, max_length=100)
    postal_code: str = Field(min_length=3, max_length=20)
    country: str = Field(default="IN", min_length=2, max_length=2)


class CheckoutRequest(BaseModel):
    shipping_address: ShippingAddressInput


class OrderItemPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    variant_id: uuid.UUID
    product_name: str
    variant_name: str | None
    sku: str
    unit_price_cents: int
    quantity: int
    line_total_cents: int


class OrderStatusHistoryPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    from_status: str | None
    to_status: str
    reason: str | None
    created_at: datetime


class OrderSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    order_number: str
    status: str
    currency: str
    total_cents: int
    placed_at: datetime | None
    created_at: datetime


class OrderDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    order_number: str
    user_id: uuid.UUID
    status: str
    currency: str
    subtotal_cents: int
    discount_cents: int
    shipping_cents: int
    tax_cents: int
    total_cents: int
    shipping_address: dict[str, Any]
    customer_email: str
    placed_at: datetime | None
    cancelled_at: datetime | None
    created_at: datetime
    items: list[OrderItemPublic]
    history: list[OrderStatusHistoryPublic]


class CheckoutResponse(BaseModel):
    order: OrderDetail
    payment_intent_id: str | None = None
    client_secret: str | None = None
    payment_mode: str = "pending"
