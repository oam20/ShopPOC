import json
import uuid
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import get_session_factory
from app.core.errors import ConflictError
from app.core.events import OutboxEvent
from app.main import create_app
from app.modules.catalog.models import Category, Product, ProductVariant
from app.modules.inventory.models import Inventory, StockReservation
from app.modules.orders.models import Order
from app.modules.orders.service import OrderService
from app.modules.payments.models import Payment, Refund
from app.modules.payments.stripe_adapter import build_stripe_signature_header
from app.scripts.seed import seed_database

CSRF = {"X-Requested-With": "XMLHttpRequest"}

SAMPLE_ADDRESS = {
    "full_name": "Om Mistry",
    "phone": "9876543210",
    "line1": "42 Residency Road",
    "city": "Bengaluru",
    "state": "Karnataka",
    "postal_code": "560025",
    "country": "IN",
}


@pytest.fixture(scope="module")
def seeded() -> None:
    seed_database()


@pytest.fixture()
def created_products() -> Generator[list[uuid.UUID], None, None]:
    product_ids: list[uuid.UUID] = []
    yield product_ids
    if product_ids:
        db = get_session_factory()()
        try:
            for pid in product_ids:
                prod = db.get(Product, pid)
                if prod is not None:
                    prod.is_active = False
            db.commit()
        finally:
            db.close()


def _create_isolated_variant(
    created_products: list[uuid.UUID],
    *,
    on_hand: int,
    price_cents: int = 250000,
) -> uuid.UUID:
    """Create a dedicated test product + variant + inventory row, soft-deleted after test."""
    db = get_session_factory()()
    try:
        cat = db.scalar(select(Category).limit(1))
        assert cat is not None
        uid = uuid.uuid4().hex[:8]
        product = Product(
            category_id=cat.id,
            name=f"Test Item {uid}",
            slug=f"test-item-{uid}",
            brand="TestBrand",
            description="Temporary test product",
        )
        db.add(product)
        db.flush()
        created_products.append(product.id)

        variant = ProductVariant(
            product_id=product.id,
            sku=f"TEST-SKU-{uid}",
            name="Default",
            options={"size": "M"},
            price_cents=price_cents,
            currency="INR",
        )
        db.add(variant)
        db.flush()

        db.add(Inventory(variant_id=variant.id, on_hand=on_hand, reserved=0, low_stock_threshold=1))
        db.commit()
        return variant.id
    finally:
        db.close()


def _register_and_fill_cart(variant_id: uuid.UUID, qty: int = 1) -> TestClient:
    client = TestClient(create_app())
    email = f"buyer-{uuid.uuid4().hex[:8]}@example.com"
    reg = client.post(
        "/api/v1/auth/register",
        headers=CSRF,
        json={"email": email, "password": "strongpassword123", "full_name": "Test Buyer"},
    )
    assert reg.status_code == 201
    add = client.post(
        "/api/v1/cart/items",
        headers=CSRF,
        json={"variant_id": str(variant_id), "quantity": qty},
    )
    assert add.status_code == 200
    return client


def test_checkout_idempotency_webhook_dedupe_and_stock_commit(
    seeded: None,
    created_products: list[uuid.UUID],
) -> None:
    variant_id = _create_isolated_variant(created_products, on_hand=5, price_cents=250000)
    client = _register_and_fill_cart(variant_id, qty=2)
    idem_key = f"idem-{uuid.uuid4().hex}"

    # 1. First checkout creates PENDING_PAYMENT order + reserves 2 units
    res1 = client.post(
        "/api/v1/checkout",
        headers={**CSRF, "Idempotency-Key": idem_key},
        json={"shipping_address": SAMPLE_ADDRESS},
    )
    assert res1.status_code == 201
    body1 = res1.json()
    order_id = body1["order"]["id"]
    pi_id = body1["payment_intent_id"]
    assert body1["order"]["status"] == "pending_payment"
    assert body1["order"]["total_cents"] == 500000  # >= 199900 -> free shipping
    assert pi_id.startswith("pi_mock_")

    # Verify inventory reserved == 2, on_hand == 5
    db = get_session_factory()()
    try:
        inv = db.get(Inventory, variant_id)
        assert inv is not None
        assert inv.on_hand == 5
        assert inv.reserved == 2
    finally:
        db.close()

    # 2. Retry with same Idempotency-Key + same payload returns same order without reserving again
    res2 = client.post(
        "/api/v1/checkout",
        headers={**CSRF, "Idempotency-Key": idem_key},
        json={"shipping_address": SAMPLE_ADDRESS},
    )
    assert res2.status_code == 201
    assert res2.json()["order"]["id"] == order_id
    assert res2.json()["payment_intent_id"] == pi_id

    # 3. Reuse same Idempotency-Key with DIFFERENT payload -> 422 IDEMPOTENCY_CONFLICT
    diff_addr = {**SAMPLE_ADDRESS, "city": "Mumbai"}
    res_conflict = client.post(
        "/api/v1/checkout",
        headers={**CSRF, "Idempotency-Key": idem_key},
        json={"shipping_address": diff_addr},
    )
    assert res_conflict.status_code == 422
    assert res_conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"

    # 4. Invalid webhook signature -> 400
    bad_wh = client.post(
        "/api/v1/webhooks/stripe",
        content=b"{}",
        headers={"Stripe-Signature": "t=123,v1=bad"},
    )
    assert bad_wh.status_code == 400

    # 5. Valid signed payment_intent.succeeded webhook -> order PAID, stock committed, outbox written
    settings = get_settings()
    event_payload = {
        "id": f"evt_test_{uuid.uuid4().hex}",
        "type": "payment_intent.succeeded",
        "data": {
            "object": {
                "id": pi_id,
                "amount": 500000,
                "currency": "inr",
                "metadata": {"order_id": order_id},
            }
        },
    }
    raw_bytes = json.dumps(event_payload).encode("utf-8")
    sig = build_stripe_signature_header(raw_bytes, settings.stripe_webhook_secret)

    wh1 = client.post("/api/v1/webhooks/stripe", content=raw_bytes, headers={"Stripe-Signature": sig})
    assert wh1.status_code == 200
    assert wh1.json()["duplicate"] is False

    # 6. Duplicate delivery of the exact same webhook event is a no-op
    wh2 = client.post("/api/v1/webhooks/stripe", content=raw_bytes, headers={"Stripe-Signature": sig})
    assert wh2.status_code == 200
    assert wh2.json()["duplicate"] is True

    # Verify order is PAID, inventory is committed (on_hand=3, reserved=0), and outbox has OrderPaid
    order_detail = client.get(f"/api/v1/orders/{order_id}").json()
    assert order_detail["status"] == "paid"
    assert [h["to_status"] for h in order_detail["history"]] == ["pending_payment", "paid"]

    db = get_session_factory()()
    try:
        inv = db.get(Inventory, variant_id)
        assert inv is not None
        assert inv.on_hand == 3
        assert inv.reserved == 0

        outbox_types = list(
            db.scalars(
                select(OutboxEvent.event_type).where(OutboxEvent.aggregate_id == uuid.UUID(order_id))
            ).all()
        )
        assert "OrderCreated" in outbox_types
        assert "OrderPaid" in outbox_types
    finally:
        db.close()


def test_cancel_order_and_invalid_state_transition(
    seeded: None,
    created_products: list[uuid.UUID],
) -> None:
    variant_id = _create_isolated_variant(created_products, on_hand=4, price_cents=100000)
    client = _register_and_fill_cart(variant_id, qty=2)

    checkout = client.post(
        "/api/v1/checkout",
        headers={**CSRF, "Idempotency-Key": f"idem-{uuid.uuid4().hex}"},
        json={"shipping_address": SAMPLE_ADDRESS},
    )
    assert checkout.status_code == 201
    order_id = checkout.json()["order"]["id"]

    cancelled = client.post(f"/api/v1/orders/{order_id}/cancel", headers=CSRF)
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"

    # Stock reservation released back to available
    db = get_session_factory()()
    try:
        inv = db.get(Inventory, variant_id)
        assert inv is not None
        assert inv.on_hand == 4
        assert inv.reserved == 0

        order_row = db.get(Order, uuid.UUID(order_id))
        assert order_row is not None
        with pytest.raises(ConflictError):
            OrderService(db).transition(order_row, "paid", reason="invalid_move")
    finally:
        db.close()


def test_late_payment_after_expiry_out_of_stock_triggers_auto_refund(
    seeded: None,
    created_products: list[uuid.UUID],
) -> None:
    variant_id = _create_isolated_variant(created_products, on_hand=1, price_cents=200000)
    client = _register_and_fill_cart(variant_id, qty=1)

    checkout = client.post(
        "/api/v1/checkout",
        headers={**CSRF, "Idempotency-Key": f"idem-{uuid.uuid4().hex}"},
        json={"shipping_address": SAMPLE_ADDRESS},
    )
    assert checkout.status_code == 201
    order_id = checkout.json()["order"]["id"]
    pi_id = checkout.json()["payment_intent_id"]

    # Simulate expiry + another buyer taking the last unit
    db = get_session_factory()()
    try:
        order_row = db.get(Order, uuid.UUID(order_id))
        assert order_row is not None
        order_row.status = "expired"
        res_row = db.scalar(
            select(StockReservation).where(StockReservation.order_id == uuid.UUID(order_id))
        )
        assert res_row is not None
        res_row.status = "expired"
        res_row.resolved_at = datetime.now(UTC)

        inv = db.get(Inventory, variant_id)
        assert inv is not None
        inv.on_hand = 0
        inv.reserved = 0
        db.commit()
    finally:
        db.close()

    # Late payment_intent.succeeded arrives -> cancels order + issues automatic refund
    settings = get_settings()
    event_payload = {
        "id": f"evt_late_{uuid.uuid4().hex}",
        "type": "payment_intent.succeeded",
        "data": {
            "object": {
                "id": pi_id,
                "amount": 200000,
                "currency": "inr",
                "metadata": {"order_id": order_id},
            }
        },
    }
    raw_bytes = json.dumps(event_payload).encode("utf-8")
    sig = build_stripe_signature_header(raw_bytes, settings.stripe_webhook_secret)
    wh = client.post("/api/v1/webhooks/stripe", content=raw_bytes, headers={"Stripe-Signature": sig})
    assert wh.status_code == 200

    order_detail = client.get(f"/api/v1/orders/{order_id}").json()
    assert order_detail["status"] == "cancelled"

    db = get_session_factory()()
    try:
        payment = db.scalar(select(Payment).where(Payment.order_id == uuid.UUID(order_id)))
        assert payment is not None
        assert payment.status == "refunded"
        refund = db.scalar(select(Refund).where(Refund.payment_id == payment.id))
        assert refund is not None
        assert refund.amount_cents == 200000
    finally:
        db.close()


def test_concurrent_checkouts_on_last_item_yields_exactly_one_winner(
    seeded: None,
    created_products: list[uuid.UUID],
) -> None:
    """ADR-003 concurrency test: 5 parallel buyers for 1 last item -> 1 success, 4 OUT_OF_STOCK."""
    variant_id = _create_isolated_variant(created_products, on_hand=1, price_cents=250000)
    buyers = [_register_and_fill_cart(variant_id, qty=1) for _ in range(5)]

    def attempt_checkout(buyer_client: TestClient) -> int:
        res = buyer_client.post(
            "/api/v1/checkout",
            headers={**CSRF, "Idempotency-Key": f"race-{uuid.uuid4().hex}"},
            json={"shipping_address": SAMPLE_ADDRESS},
        )
        return res.status_code

    with ThreadPoolExecutor(max_workers=5) as pool:
        statuses = list(pool.map(attempt_checkout, buyers))

    assert statuses.count(201) == 1
    assert statuses.count(409) == 4

    db = get_session_factory()()
    try:
        inv = db.get(Inventory, variant_id)
        assert inv is not None
        assert inv.on_hand == 1
        assert inv.reserved == 1

        active_reservations = list(
            db.scalars(
                select(StockReservation).where(
                    StockReservation.variant_id == variant_id,
                    StockReservation.status == "active",
                )
            ).all()
        )
        assert len(active_reservations) == 1
    finally:
        db.close()
