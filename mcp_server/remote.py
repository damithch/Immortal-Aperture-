"""MCP server over HTTP, for hosting on Vercel (or any ASGI host).

The stdio server in server.py is for running on your own computer. This module serves the same
tools over the MCP "streamable HTTP" transport at /mcp, so a hosted AI assistant can reach them.

Your finances sit behind this URL, so every request to /mcp needs a secret token:
- `Authorization: Bearer <token>` header (preferred), or
- `?key=<token>` in the URL, for clients that can't send headers. The full URL then works like
  a password, and may appear in request logs, so prefer the header where the client allows it.

The token comes from the APERTURE_API_TOKEN environment variable. If it isn't set, /mcp refuses
every request, so a missing setting never leaves the data open.

Serverless hosts run on UTC. Set APERTURE_TIMEZONE (for example `<+0530>-5:30`, the POSIX form
of UTC+05:30, which works even where the host has no time zone files) so "today" means your day.

Run locally: uvicorn mcp_server.remote:app --port 8000
"""

import hmac
import json
import os
import time
from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any
from urllib.parse import parse_qs

from mcp.server.transport_security import TransportSecuritySettings

from mcp_server.server import mcp

TOKEN_ENV_VAR = "APERTURE_API_TOKEN"
TIMEZONE_ENV_VAR = "APERTURE_TIMEZONE"
MIN_TOKEN_LENGTH = 32

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]


def request_token(scope: Scope) -> str | None:
    """Return the token a request sent, from the Authorization header or the `key` query value."""
    for name, value in scope.get("headers", []):
        if name == b"authorization":
            scheme, _, token = value.decode("latin-1").partition(" ")
            if scheme.lower() == "bearer" and token.strip():
                return token.strip()
    query = parse_qs(scope.get("query_string", b"").decode("latin-1"))
    keys = query.get("key")
    return keys[0] if keys else None


def token_matches(sent: str | None, expected: str) -> bool:
    """Compare tokens in constant time, so response timing doesn't leak the secret."""
    if sent is None:
        return False
    return hmac.compare_digest(sent.encode(), expected.encode())


async def send_json(send: Send, status: int, body: dict[str, str]) -> None:
    """Send a small JSON response."""
    payload = json.dumps(body).encode()
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(payload)).encode()),
            ],
        }
    )
    await send({"type": "http.response.body", "body": payload})


class TokenAuth:
    """ASGI middleware: lets a request through to the MCP app only with the right token.

    GET / answers {"status": "ok"} without a token, so you can check the deployment is up.
    It shows no data.
    """

    def __init__(self, app: ASGIApp, env_var: str = TOKEN_ENV_VAR) -> None:
        self.app = app
        self.env_var = env_var

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)  # lifespan events start the MCP session manager
            return

        if scope["path"] in ("/", "") and scope["method"] == "GET":
            await send_json(send, 200, {"status": "ok"})
            return

        expected = os.getenv(self.env_var, "").strip()
        if len(expected) < MIN_TOKEN_LENGTH:
            await send_json(
                send, 503, {"error": f"{self.env_var} is not set (or shorter than 32 chars)."}
            )
            return
        if not token_matches(request_token(scope), expected):
            await send_json(send, 401, {"error": "Missing or wrong token."})
            return

        await self.app(scope, receive, send)


def use_local_timezone(env_var: str = TIMEZONE_ENV_VAR) -> None:
    """Make dt.date.today() follow the owner's time zone, if `env_var` names one."""
    timezone = os.getenv(env_var, "").strip()
    if timezone:
        os.environ["TZ"] = timezone
        time.tzset()


def build_app() -> ASGIApp:
    """Build the HTTP app: the MCP tools at /mcp, behind TokenAuth.

    Stateless mode answers each request on its own, because serverless functions don't keep
    memory between requests. JSON responses (instead of a stream) suit short tool calls.
    The token check replaces the localhost-only Host check, which would block a public URL.
    """
    use_local_timezone()
    mcp.settings.stateless_http = True
    mcp.settings.json_response = True
    mcp.settings.streamable_http_path = "/mcp"
    mcp.settings.transport_security = TransportSecuritySettings(
        enable_dns_rebinding_protection=False
    )
    return TokenAuth(mcp.streamable_http_app())


app = build_app()
