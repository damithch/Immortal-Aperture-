"""The secret token, and the sign-in cookie the dashboard uses.

Everything private (the MCP tools at /mcp and the dashboard's /api/ endpoints) sits behind one
secret: the APERTURE_API_TOKEN environment variable, at least 32 characters. Nothing is open
when it's missing: every private request is refused.

- The MCP server and scripts send the token itself (Authorization: Bearer <token>).
- The dashboard asks for the token once on the sign-in screen. The server then sets a cookie
  that holds an expiry time and a signature made from the token (HMAC). The cookie never
  holds the token itself, and changing the token signs every browser out.
"""

import hashlib
import hmac
import os
import time
from collections.abc import Iterable
from urllib.parse import parse_qs

TOKEN_ENV_VAR = "APERTURE_API_TOKEN"
MIN_TOKEN_LENGTH = 32
SESSION_COOKIE = "aperture_session"
SESSION_SECONDS = 30 * 24 * 60 * 60  # 30 days, then sign in again


def expected_token(env_var: str = TOKEN_ENV_VAR) -> str | None:
    """The token from the environment, or None if it's missing or too short to be safe."""
    token = os.getenv(env_var, "").strip()
    return token if len(token) >= MIN_TOKEN_LENGTH else None


def request_token(headers: Iterable[tuple[bytes, bytes]], query_string: bytes) -> str | None:
    """Return the token a request sent, from the Authorization header or the `key` query value."""
    for name, value in headers:
        if name == b"authorization":
            scheme, _, token = value.decode("latin-1").partition(" ")
            if scheme.lower() == "bearer" and token.strip():
                return token.strip()
    keys = parse_qs(query_string.decode("latin-1")).get("key")
    return keys[0] if keys else None


def token_matches(sent: str | None, expected: str) -> bool:
    """Compare tokens in constant time, so response timing doesn't leak the secret."""
    if sent is None:
        return False
    return hmac.compare_digest(sent.encode(), expected.encode())


def _signature(token: str, expires: int) -> str:
    """HMAC-SHA256 of the expiry time, keyed with the token."""
    return hmac.new(token.encode(), f"dashboard:{expires}".encode(), hashlib.sha256).hexdigest()


def make_session(token: str, now: float | None = None) -> str:
    """A cookie value that proves the browser knew the token, valid for SESSION_SECONDS."""
    expires = int(now if now is not None else time.time()) + SESSION_SECONDS
    return f"{expires}.{_signature(token, expires)}"


def session_valid(value: str | None, token: str, now: float | None = None) -> bool:
    """True if `value` is a cookie made by make_session with this token and not expired."""
    if not value:
        return False
    expires_text, _, signature = value.partition(".")
    if not expires_text.isdigit():
        return False
    expires = int(expires_text)
    if expires < (now if now is not None else time.time()):
        return False
    return hmac.compare_digest(signature.encode(), _signature(token, expires).encode())
