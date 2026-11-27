import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.scripts.seed import seed_database


@pytest.fixture(scope="module")
def seeded_client() -> TestClient:
    seed_database()
    return TestClient(create_app())


def test_list_categories_returns_seeded_tree(seeded_client: TestClient) -> None:
    res = seeded_client.get("/api/v1/categories")
    assert res.status_code == 200
    slugs = [c["slug"] for c in res.json()]
    assert "apparel" in slugs
    assert "t-shirts" in slugs
    assert "electronics" in slugs


def test_list_products_and_cursor_pagination(seeded_client: TestClient) -> None:
    page1 = seeded_client.get("/api/v1/products?limit=3")
    assert page1.status_code == 200
    body1 = page1.json()
    assert len(body1["items"]) == 3
    assert body1["next_cursor"] is not None

    page2 = seeded_client.get(f"/api/v1/products?limit=3&cursor={body1['next_cursor']}")
    assert page2.status_code == 200
    body2 = page2.json()
    assert len(body2["items"]) == 3

    ids1 = {item["id"] for item in body1["items"]}
    ids2 = {item["id"] for item in body2["items"]}
    assert ids1.isdisjoint(ids2)


def test_parent_category_includes_subcategory_products(seeded_client: TestClient) -> None:
    res = seeded_client.get("/api/v1/categories/apparel/products")
    assert res.status_code == 200
    slugs = {item["slug"] for item in res.json()["items"]}
    assert "classic-cotton-tee" in slugs
    assert "fleece-studio-hoodie" in slugs


def test_product_detail_returns_variants_and_live_stock(seeded_client: TestClient) -> None:
    res = seeded_client.get("/api/v1/products/classic-cotton-tee")
    assert res.status_code == 200
    body = res.json()
    assert body["slug"] == "classic-cotton-tee"
    assert len(body["variants"]) == 3

    by_sku = {v["sku"]: v for v in body["variants"]}
    assert by_sku["NL-TEE-BLU-M"]["in_stock"] is True
    assert by_sku["NL-TEE-BLU-M"]["available_stock"] >= 1
    assert by_sku["NL-TEE-BLK-M"]["in_stock"] is False
    assert by_sku["NL-TEE-BLK-M"]["available_stock"] == 0


def test_missing_product_returns_404_envelope(seeded_client: TestClient) -> None:
    res = seeded_client.get("/api/v1/products/does-not-exist")
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "NOT_FOUND"
