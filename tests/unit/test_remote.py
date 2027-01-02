"""Unit tests for the HTTP app: the token check, /mcp and the dashboard page (no database)."""

from collections.abc import Iterator
from typing import Any

import pytest
from starlette.testclient import TestClient

from mcp_server import remote

TOKEN = "t" * 40
MCP_HEADERS = {"accept": "application/json, text/event-stream"}
INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "0"},
    },
}
LIST_TOOLS = {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    with TestClient(remote.app) as test_client:  # runs the lifespan, like Vercel does
        yield test_client


@pytest.fixture(autouse=True)
def token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(remote.TOKEN_ENV_VAR, TOKEN)


def post(client: TestClient, body: dict[str, Any], **kwargs: Any) -> Any:
    headers = {**MCP_HEADERS, **kwargs.pop("headers", {})}
    return client.post("/mcp", json=body, headers=headers, **kwargs)


def test_health_check_needs_no_token_and_shows_no_data(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_home_page_is_the_dashboard(client: TestClient) -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "Immortal Aperture" in response.text


def test_refuses_a_request_without_a_token(client: TestClient) -> None:
    assert post(client, INITIALIZE).status_code == 401


def test_refuses_a_wrong_token(client: TestClient) -> None:
    response = post(client, INITIALIZE, headers={"authorization": "Bearer wrong"})

    assert response.status_code == 401


def test_refuses_everything_when_the_token_is_not_set(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(remote.TOKEN_ENV_VAR)

    response = post(client, INITIALIZE, headers={"authorization": f"Bearer {TOKEN}"})

    assert response.status_code == 503


def test_refuses_a_token_that_is_too_short(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(remote.TOKEN_ENV_VAR, "short")

    assert post(client, INITIALIZE, headers={"authorization": "Bearer short"}).status_code == 503


def test_answers_initialize_with_the_bearer_token(client: TestClient) -> None:
    response = post(client, INITIALIZE, headers={"authorization": f"Bearer {TOKEN}"})

    assert response.status_code == 200
    assert response.json()["result"]["serverInfo"]["name"] == "immortal-aperture"


def test_lists_the_tools_with_the_token_in_the_url(client: TestClient) -> None:
    response = post(client, LIST_TOOLS, params={"key": TOKEN})

    assert response.status_code == 200
    names = {tool["name"] for tool in response.json()["result"]["tools"]}
    assert {"add_transaction", "today", "monthly_summary"} <= names


def test_request_token_prefers_the_header() -> None:
    scope = {"headers": [(b"authorization", b"Bearer from-header")], "query_string": b"key=q"}

    assert remote.request_token(scope) == "from-header"


def test_request_token_is_none_when_nothing_is_sent() -> None:
    assert remote.request_token({"headers": [], "query_string": b""}) is None


def test_use_local_timezone_sets_the_process_time_zone(monkeypatch: pytest.MonkeyPatch) -> None:
    import time

    monkeypatch.setenv(remote.TIMEZONE_ENV_VAR, "<+0530>-5:30")
    monkeypatch.setenv("TZ", "UTC")
    remote.use_local_timezone()
    try:
        assert time.localtime().tm_gmtoff == 5 * 3600 + 30 * 60
    finally:
        monkeypatch.setenv("TZ", "UTC")
        time.tzset()
