"""Unit tests for the dashboard's web layer: sign-in, protection and request checks.

No database: the tests only reach endpoints up to the point they'd connect.
"""

from collections.abc import Iterator

import pytest
from starlette.testclient import TestClient

from api import auth, web

TOKEN = "t" * 40


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv(auth.TOKEN_ENV_VAR, TOKEN)
    with TestClient(web.build_web_app()) as test_client:
        yield test_client


def test_page_and_scripts_are_served_without_signing_in(client: TestClient) -> None:
    assert client.get("/").status_code == 200
    assert client.get("/js/main.js").status_code == 200
    assert client.get("/styles.css").status_code == 200


def test_data_needs_signing_in(client: TestClient) -> None:
    for path in ["/api/today", "/api/wallets", "/api/month", "/api/year", "/api/goals"]:
        assert client.get(path).status_code == 401, path
    assert client.post("/api/transactions", json={}).status_code == 401


def test_everything_private_is_refused_without_a_token_set(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(auth.TOKEN_ENV_VAR)

    assert client.get("/api/today").status_code == 503
    assert client.post("/api/login", json={"token": TOKEN}).status_code == 503
    assert client.get("/api/session").json() == {"signed_in": False, "ready": False}


def test_wrong_token_does_not_sign_in(client: TestClient) -> None:
    response = client.post("/api/login", json={"token": "wrong"})

    assert response.status_code == 401
    assert auth.SESSION_COOKIE not in response.cookies


def test_sign_in_sets_a_strict_http_only_cookie(client: TestClient) -> None:
    response = client.post("/api/login", json={"token": TOKEN})

    assert response.status_code == 200
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie and "Path=/api" in cookie
    assert TOKEN not in cookie
    assert client.get("/api/session").json() == {"signed_in": True, "ready": True}


def test_cookie_is_secure_behind_https(client: TestClient) -> None:
    response = client.post(
        "/api/login", json={"token": TOKEN}, headers={"x-forwarded-proto": "https"}
    )

    assert "Secure" in response.headers["set-cookie"]


def test_sign_out_clears_the_cookie(client: TestClient) -> None:
    client.post("/api/login", json={"token": TOKEN})
    client.post("/api/logout")

    assert client.get("/api/session").json()["signed_in"] is False


def test_login_only_takes_json(client: TestClient) -> None:
    response = client.post("/api/login", data={"token": TOKEN})

    assert response.status_code == 400


def test_bad_values_are_refused_before_the_database(client: TestClient) -> None:
    headers = {"authorization": f"Bearer {TOKEN}"}
    cases = [
        {"type": "gift", "amount": 100, "category": "food"},
        {"type": "expense", "amount": 0, "category": "food"},
        {"type": "expense", "amount": 1.5, "category": "food"},
        {"type": "expense", "amount": 100, "category": "  "},
        {"type": "expense", "amount": 100, "category": "food", "engine": "salary"},
        {"type": "expense", "amount": 100, "category": "food", "date": "tomorrow"},
    ]
    for body in cases:
        response = client.post("/api/transactions", json=body, headers=headers)
        assert response.status_code == 400, body
    assert client.get("/api/month?month=12-2026", headers=headers).status_code == 400
    assert client.get("/api/forecast?saving=x&rank=1", headers=headers).status_code == 400


def test_database_settings_missing_is_a_clear_error(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setattr("aperture.config.load_dotenv", lambda *a, **k: False, raising=False)

    response = client.get("/api/today", headers={"authorization": f"Bearer {TOKEN}"})

    assert response.status_code == 503
    assert "error" in response.json()
