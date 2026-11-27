import uuid

from pydantic import BaseModel, Field


class AddCartItemRequest(BaseModel):
    variant_id: uuid.UUID
    quantity: int = Field(default=1, ge=1, le=99)


class UpdateCartItemRequest(BaseModel):
    quantity: int = Field(ge=0, le=99)


class CartItemPublic(BaseModel):
    id: uuid.UUID
    variant_id: uuid.UUID
    sku: str
    product_name: str
    product_slug: str
    variant_name: str | None
    image_url: str | None
    unit_price_cents: int
    compare_at_price_cents: int | None
    currency: str
    quantity: int
    line_total_cents: int
    available_stock: int
    in_stock: bool


class CartPublic(BaseModel):
    mode: str  # "user" | "guest"
    items: list[CartItemPublic]
    total_quantity: int
    subtotal_cents: int
    currency: str
