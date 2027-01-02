"""Unit tests for the token and the dashboard's sign-in cookie (no database)."""

import pytest

from api import auth

TOKEN = "t" * 40
NOW = 1_800_000_000


def test_expected_token_needs_32_characters(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(auth.TOKEN_ENV_VAR, "short")
    assert auth.expected_token() is None
    monkeypatch.setenv(auth.TOKEN_ENV_VAR, f"  {TOKEN}  ")
    assert auth.expected_token() == TOKEN
    monkeypatch.delenv(auth.TOKEN_ENV_VAR)
    assert auth.expected_token() is None


def test_request_token_reads_the_header_then_the_key() -> None:
    headers = [(b"authorization", b"Bearer abc")]
    assert auth.request_token(headers, b"key=xyz") == "abc"
    assert auth.request_token([], b"key=xyz") == "xyz"
    assert auth.request_token([], b"") is None


def test_session_is_valid_until_it_expires() -> None:
    cookie = auth.make_session(TOKEN, now=NOW)

    assert TOKEN not in cookie  # the cookie never holds the token itself
    assert auth.session_valid(cookie, TOKEN, now=NOW + 60)
    assert not auth.session_valid(cookie, TOKEN, now=NOW + auth.SESSION_SECONDS + 1)


def test_session_fails_with_another_token_or_a_changed_cookie() -> None:
    cookie = auth.make_session(TOKEN, now=NOW)
    expires, _, signature = cookie.partition(".")

    assert not auth.session_valid(cookie, "u" * 40, now=NOW)
    assert not auth.session_valid(f"{int(expires) + 999}.{signature}", TOKEN, now=NOW)
    assert not auth.session_valid("garbage", TOKEN, now=NOW)
    assert not auth.session_valid(None, TOKEN, now=NOW)
