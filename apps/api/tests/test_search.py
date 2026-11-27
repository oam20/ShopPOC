import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.scripts.seed import seed_database


@pytest.fixture(scope="module")
def seeded_client() -> TestClient:
    seed_database()
    return TestClient(create_app())


def test_search_by_keyword_matches_product(seeded_client: TestClient) -> None:
    res = seeded_client.get("/api/v1/search?q=wireless+headphones")
    assert res.status_code == 200
    slugs = [item["slug"] for item in res.json()["items"]]
    assert "anc-wireless-headphones" in slugs


def test_search_handles_typos_with_trigram_similarity(seeded_client: TestClient) -> None:
    res = seeded_client.get("/api/v1/search?q=hodie")
    assert res.status_code == 200
    slugs = [item["slug"] for item in res.json()["items"]]
    assert "fleece-studio-hoodie" in slugs


def test_search_filters_by_price_and_category(seeded_client: TestClient) -> None:
    res = seeded_client.get("/api/v1/search?category=apparel&min_price=200000&max_price=400000")
    assert res.status_code == 200
    items = res.json()["items"]
    assert len(items) == 1
    assert items[0]["slug"] == "fleece-studio-hoodie"


def test_search_sort_price_asc_and_cursor_pagination(seeded_client: TestClient) -> None:
    p1 = seeded_client.get("/api/v1/search?sort=price_asc&limit=3")
    assert p1.status_code == 200
    b1 = p1.json()
    assert len(b1["items"]) == 3
    prices1 = [i["price_from_cents"] for i in b1["items"]]
    assert prices1 == sorted(prices1)
    assert b1["next_cursor"] is not None

    p2 = seeded_client.get(f"/api/v1/search?sort=price_asc&limit=3&cursor={b1['next_cursor']}")
    assert p2.status_code == 200
    b2 = p2.json()
    ids1 = {i["id"] for i in b1["items"]}
    ids2 = {i["id"] for i in b2["items"]}
    assert ids1.isdisjoint(ids2)


def test_search_suggest_and_sql_injection_safety(seeded_client: TestClient) -> None:
    sug = seeded_client.get("/api/v1/search/suggest?q=key")
    assert sug.status_code == 200
    assert any(item["slug"] == "tactile-75-keyboard" for item in sug.json())

    # Parameterized websearch_to_tsquery must treat SQL injection strings safely
    inj = seeded_client.get("/api/v1/search?q='; DROP TABLE products; --")
    assert inj.status_code == 200
