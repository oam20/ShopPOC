import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture()
def client() -> TestClient:
    return TestClient(create_app())


def test_post_without_csrf_header_is_rejected(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "csrf@example.com", "password": "password123", "full_name": "Test User"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "CSRF_HEADER_MISSING"


def test_register_login_me_refresh_rotation_and_reuse_detection(client: TestClient) -> None:
    email = f"learner-{uuid.uuid4().hex[:8]}@example.com"
    headers = {"X-Requested-With": "XMLHttpRequest"}

    # 1. Register sets HttpOnly cookies and returns user
    reg = client.post(
        "/api/v1/auth/register",
        headers=headers,
        json={"email": email, "password": "strongpassword123", "full_name": "Om Learner"},
    )
    assert reg.status_code == 201
    assert reg.json()["user"]["email"] == email
    assert reg.json()["user"]["role"] == "customer"
    assert "access_token" in reg.cookies
    assert "refresh_token" in reg.cookies

    # 2. Duplicate registration returns 409 EMAIL_TAKEN
    dup = client.post(
        "/api/v1/auth/register",
        headers=headers,
        json={"email": email.upper(), "password": "strongpassword123", "full_name": "Om Learner"},
    )
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "EMAIL_TAKEN"

    # 3. /me works using the HttpOnly access_token cookie
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["email"] == email

    # 4. Capture the first refresh token, then rotate via /refresh
    first_refresh = reg.cookies.get("refresh_token")
    assert first_refresh is not None

    ref = client.post("/api/v1/auth/refresh", headers=headers)
    assert ref.status_code == 200
    second_refresh = ref.cookies.get("refresh_token")
    assert second_refresh is not None
    assert second_refresh != first_refresh

    # 5. Reuse detection: replaying the old (already rotated) refresh token fails AND revokes the family
    replay_client = TestClient(create_app())
    replay_client.cookies.set("refresh_token", first_refresh)
    replay = replay_client.post("/api/v1/auth/refresh", headers=headers)
    assert replay.status_code == 401

    # Now even the newer token in the same family must be rejected
    second_client = TestClient(create_app())
    second_client.cookies.set("refresh_token", second_refresh)
    after_reuse = second_client.post("/api/v1/auth/refresh", headers=headers)
    assert after_reuse.status_code == 401

    # 6. Fresh login still works and issues a new family
    login = client.post(
        "/api/v1/auth/login",
        headers=headers,
        json={"email": email, "password": "strongpassword123"},
    )
    assert login.status_code == 200
    assert login.json()["user"]["email"] == email

    # 7. Logout clears cookies
    logout = client.post("/api/v1/auth/logout", headers=headers)
    assert logout.status_code == 204
