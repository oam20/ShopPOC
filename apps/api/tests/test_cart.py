import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.scripts.seed import seed_database

CSRF = {"X-Requested-With": "XMLHttpRequest"}


@pytest.fixture(scope="module")
def seeded_variants() -> dict[str, dict[str, str]]:
    seed_database()
    client = TestClient(create_app())
    tee = client.get("/api/v1/products/classic-cotton-tee").json()
    hoodie = client.get("/api/v1/products/fleece-studio-hoodie").json()
    by_sku = {v["sku"]: v for v in [*tee["variants"], *hoodie["variants"]]}
    return by_sku


def test_guest_cart_flow_and_stock_validation(seeded_variants: dict[str, dict[str, str]]) -> None:
    client = TestClient(create_app())
    in_stock_id = seeded_variants["NL-TEE-BLU-M"]["id"]
    out_of_stock_id = seeded_variants["NL-TEE-BLK-M"]["id"]

    # 1. Empty guest cart initially
    empty = client.get("/api/v1/cart")
    assert empty.status_code == 200
    assert empty.json()["mode"] == "guest"
    assert empty.json()["items"] == []

    # 2. Cannot add out-of-stock variant
    oos = client.post(
        "/api/v1/cart/items",
        headers=CSRF,
        json={"variant_id": out_of_stock_id, "quantity": 1},
    )
    assert oos.status_code == 409
    assert oos.json()["error"]["code"] == "OUT_OF_STOCK"

    # 3. Add in-stock variant sets signed guest_cart_id cookie and computes subtotal
    added = client.post(
        "/api/v1/cart/items",
        headers=CSRF,
        json={"variant_id": in_stock_id, "quantity": 2},
    )
    assert added.status_code == 200
    assert "guest_cart_id" in added.cookies
    body = added.json()
    assert body["mode"] == "guest"
    assert body["total_quantity"] == 2
    assert body["subtotal_cents"] == int(seeded_variants["NL-TEE-BLU-M"]["price_cents"]) * 2

    # 4. Update quantity via PATCH
    updated = client.patch(
        f"/api/v1/cart/items/{in_stock_id}",
        headers=CSRF,
        json={"quantity": 3},
    )
    assert updated.status_code == 200
    assert updated.json()["total_quantity"] == 3

    # 5. Tampered cookie is safely ignored
    tampered = TestClient(create_app())
    tampered.cookies.set("guest_cart_id", "fake-id.badsignature")
    assert tampered.get("/api/v1/cart").json()["items"] == []

    # 6. Delete item
    deleted = client.delete(f"/api/v1/cart/items/{in_stock_id}", headers=CSRF)
    assert deleted.status_code == 200
    assert deleted.json()["items"] == []


def test_guest_cart_merges_into_user_cart_on_login(
    seeded_variants: dict[str, dict[str, str]],
) -> None:
    client = TestClient(create_app())
    tee_id = seeded_variants["NL-TEE-BLU-M"]["id"]
    hoodie_id = seeded_variants["NL-HD-SLT-M"]["id"]

    # 1. Guest adds items before signing in
    client.post("/api/v1/cart/items", headers=CSRF, json={"variant_id": tee_id, "quantity": 2})
    client.post("/api/v1/cart/items", headers=CSRF, json={"variant_id": hoodie_id, "quantity": 1})

    # 2. Register a new user
    email = f"cart-user-{uuid.uuid4().hex[:8]}@example.com"
    reg = client.post(
        "/api/v1/auth/register",
        headers=CSRF,
        json={"email": email, "password": "strongpassword123", "full_name": "Cart User"},
    )
    assert reg.status_code == 201

    # 3. Merge guest cart into persistent DB user cart
    merged = client.post("/api/v1/cart/merge", headers=CSRF)
    assert merged.status_code == 200
    body = merged.json()
    assert body["mode"] == "user"
    assert body["total_quantity"] == 3
    assert len(body["items"]) == 2

    # 4. User cart persists in Postgres across a fresh client session
    fresh_client = TestClient(create_app())
    login = fresh_client.post(
        "/api/v1/auth/login",
        headers=CSRF,
        json={"email": email, "password": "strongpassword123"},
    )
    assert login.status_code == 200
    persisted = fresh_client.get("/api/v1/cart").json()
    assert persisted["mode"] == "user"
    assert persisted["total_quantity"] == 3
