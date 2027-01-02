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

The same app serves the web dashboard (api/web.py and web/) for every other path, and
GET /health answers {"status": "ok"} without a token.

Run locally: uvicorn mcp_server.remote:app --port 8000
"""

import json
import os
import time
from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any

from mcp.server.transport_security import TransportSecuritySettings

from api import auth
from api.web import build_web_app
from mcp_server.server import mcp

TOKEN_ENV_VAR = auth.TOKEN_ENV_VAR
TIMEZONE_ENV_VAR = "APERTURE_TIMEZONE"
MIN_TOKEN_LENGTH = auth.MIN_TOKEN_LENGTH
token_matches = auth.token_matches

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]


def request_token(scope: Scope) -> str | None:
    """Return the token a request sent, from the Authorization header or the `key` query value."""
    return auth.request_token(scope.get("headers", []), scope.get("query_string", b""))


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
    """ASGI middleware: lets a request through to the MCP app only with the right token."""

    def __init__(self, app: ASGIApp, env_var: str = TOKEN_ENV_VAR) -> None:
        self.app = app
        self.env_var = env_var

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)  # lifespan events start the MCP session manager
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


class SplitByPath:
    """Send /mcp requests to the MCP app and everything else to the web dashboard.

    Lifespan events (start-up and shut-down) go to the MCP app, which needs them to start its
    session manager. The dashboard needs none.
    """

    def __init__(self, mcp_app: ASGIApp, web_app: ASGIApp) -> None:
        self.mcp_app = mcp_app
        self.web_app = web_app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "")
        if scope["type"] == "lifespan" or path == "/mcp" or path.startswith("/mcp/"):
            await self.mcp_app(scope, receive, send)
        else:
            await self.web_app(scope, receive, send)


def build_app() -> ASGIApp:
    """Build the HTTP app: the MCP tools at /mcp behind TokenAuth, and the dashboard.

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
    return SplitByPath(TokenAuth(mcp.streamable_http_app()), build_web_app())


app = build_app()
