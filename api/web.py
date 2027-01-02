"""The web dashboard: the page in web/ and the JSON endpoints it reads, under /api/.

Thin layer, like the CLI and the MCP server: check the request, open a connection, call a
function in aperture/dashboard.py or aperture/reports.py, and send the answer back as JSON.

Every /api/ endpoint except sign-in needs the sign-in cookie (see api/auth.py) or the token
in an Authorization header. The page itself holds no data, so it's served to anyone; it shows
the sign-in screen until the browser is signed in.
"""

import datetime as dt
import sys
from collections.abc import Awaitable, Callable
from functools import wraps
from pathlib import Path

import psycopg
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from aperture import dashboard, db, reports
from aperture.config import ConfigError
from aperture.models import Transaction, Transfer, normalize_category
from api import auth

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
NOTE_MAX = 200

Handler = Callable[[Request, dict | None], Response]
AsyncHandler = Callable[[Request], Awaitable[Response]]


class BadRequest(ValueError):
    """The request's values don't fit; the message says why."""


def error(status: int, message: str) -> JSONResponse:
    """A JSON error with a short message and no internal details."""
    return JSONResponse({"error": message}, status_code=status)


def signed_in(request: Request, token: str) -> bool:
    """True if the request has a valid sign-in cookie or sends the token itself."""
    if auth.session_valid(request.cookies.get(auth.SESSION_COOKIE), token):
        return True
    sent = auth.request_token(request.headers.raw, b"")  # no ?key= for the dashboard API
    return auth.token_matches(sent, token)


def private(handler: Handler) -> AsyncHandler:
    """Wrap an endpoint so it answers only signed-in requests, and turn failures into JSON.

    The endpoint itself is a plain function `handler(request, body)`: `body` is the JSON
    object sent with a POST, or None for a GET. It runs in a worker thread, because the
    database calls wait on the network.
    """

    @wraps(handler)
    async def wrapper(request: Request) -> Response:
        token = auth.expected_token()
        if token is None:
            return error(503, f"{auth.TOKEN_ENV_VAR} is not set (or shorter than 32 chars).")
        if not signed_in(request, token):
            return error(401, "Sign in first.")
        try:
            body = await json_body(request) if request.method == "POST" else None
            return await run_in_threadpool(handler, request, body)
        except BadRequest as problem:
            return error(400, str(problem))
        except ConfigError as problem:
            return error(503, str(problem))
        except psycopg.Error as problem:
            print(f"Database error: {type(problem).__name__}", file=sys.stderr)
            return error(502, "The database request failed.")

    return wrapper


def today() -> dt.date:
    """Today in the owner's time zone (remote.py sets TZ from APERTURE_TIMEZONE)."""
    return dt.date.today()


async def json_body(request: Request) -> dict:
    """The request's JSON object. Only JSON is accepted, which also blocks form posts from
    other sites (they can't send application/json without the browser asking first)."""
    if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
        raise BadRequest("Send JSON.")
    try:
        body = await request.json()
    except ValueError:
        raise BadRequest("That isn't valid JSON.") from None
    if not isinstance(body, dict):
        raise BadRequest("Send a JSON object.")
    return body


def whole_rupees(value: object, name: str) -> int:
    """A positive whole number of rupees, or BadRequest."""
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise BadRequest(f"{name} must be whole rupees, more than 0.")
    return value


def optional_text(value: object, name: str, limit: int = NOTE_MAX) -> str | None:
    """Trimmed text, None when blank or missing, or BadRequest."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise BadRequest(f"{name} must be text.")
    value = value.strip()
    if len(value) > limit:
        raise BadRequest(f"{name} is too long (at most {limit} characters).")
    return value or None


def optional_date(value: object) -> dt.date:
    """A YYYY-MM-DD date, or today when missing."""
    if value is None:
        return today()
    try:
        return dt.date.fromisoformat(str(value))
    except ValueError:
        raise BadRequest("date must look like YYYY-MM-DD.") from None


def transaction_from(body: dict) -> Transaction:
    """Build a Transaction from a request body, checking each value like the MCP tool does."""
    kind = body.get("type")
    if kind not in ("income", "expense"):
        raise BadRequest('type must be "income" or "expense".')
    engine = body.get("engine")
    if engine is not None and (kind != "income" or engine not in ("salary", "side", "ownership")):
        raise BadRequest("engine is salary, side or ownership, and only for income.")
    fixed = body.get("kind")
    if fixed is not None and fixed not in ("fixed", "variable"):
        raise BadRequest('kind must be "fixed" or "variable".')
    from_parents = body.get("from_parents", False)
    if not isinstance(from_parents, bool):
        raise BadRequest("from_parents must be true or false.")
    try:
        category = normalize_category(str(body.get("category") or ""))
    except ValueError as problem:
        raise BadRequest(str(problem)) from None
    return Transaction(
        date=optional_date(body.get("date")),
        amount=whole_rupees(body.get("amount"), "amount"),
        type=kind,
        category=category,
        kind=fixed,
        engine=engine,
        note=optional_text(body.get("note"), "note"),
        wallet=optional_text(body.get("wallet"), "wallet", 40),
        from_parents=from_parents,
        project=optional_text(body.get("project"), "project", 80),
    )


def month_param(request: Request) -> dt.date:
    """?month=YYYY-MM, or this month."""
    text = request.query_params.get("month")
    if not text:
        return today().replace(day=1)
    try:
        return dt.datetime.strptime(text, "%Y-%m").date()
    except ValueError:
        raise BadRequest("month must look like YYYY-MM.") from None


def int_param(request: Request, name: str, default: int | None = None) -> int:
    """A whole-number query value, or BadRequest."""
    text = request.query_params.get(name)
    if text is None and default is not None:
        return default
    try:
        return int(text or "")
    except ValueError:
        raise BadRequest(f"{name} must be a whole number.") from None


# ----- public endpoints -----


def health(request: Request) -> Response:
    """Lets you check the deployment is up. Shows no data."""
    return JSONResponse({"status": "ok"})


async def login(request: Request) -> Response:
    """Check the token typed on the sign-in screen and set the sign-in cookie."""
    token = auth.expected_token()
    if token is None:
        return error(503, f"{auth.TOKEN_ENV_VAR} is not set (or shorter than 32 chars).")
    try:
        sent = (await json_body(request)).get("token")
    except BadRequest as problem:
        return error(400, str(problem))
    if not isinstance(sent, str) or not auth.token_matches(sent.strip(), token):
        return error(401, "That token isn't right.")
    response = JSONResponse({"signed_in": True})
    secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    response.set_cookie(
        auth.SESSION_COOKIE,
        auth.make_session(token),
        max_age=auth.SESSION_SECONDS,
        httponly=True,  # page scripts can't read it
        secure=secure,  # only sent over https once hosted
        samesite="strict",  # never sent with requests started by other sites
        path="/api",
    )
    return response


def logout(request: Request) -> Response:
    """Sign this browser out."""
    response = JSONResponse({"signed_in": False})
    response.delete_cookie(auth.SESSION_COOKIE, path="/api")
    return response


def session(request: Request) -> Response:
    """Whether this browser is signed in, so the page knows which screen to show."""
    token = auth.expected_token()
    return JSONResponse(
        {"signed_in": token is not None and signed_in(request, token), "ready": token is not None}
    )


# ----- private endpoints -----


@private
def get_today(request: Request, body: dict | None) -> Response:
    with db.connect() as conn:
        return JSONResponse(dashboard.today_data(conn, today()))


@private
def get_wallets(request: Request, body: dict | None) -> Response:
    with db.connect() as conn:
        return JSONResponse(dashboard.wallets_data(conn, today()))


@private
def get_month(request: Request, body: dict | None) -> Response:
    month = month_param(request)
    with db.connect() as conn:
        return JSONResponse(dashboard.month_data(conn, month))


@private
def get_year(request: Request, body: dict | None) -> Response:
    year = int_param(request, "year", today().year)
    if not 2000 <= year <= 2100:
        raise BadRequest("year must be between 2000 and 2100.")
    with db.connect() as conn:
        return JSONResponse(dashboard.year_data(conn, year))


@private
def get_goals(request: Request, body: dict | None) -> Response:
    with db.connect() as conn:
        return JSONResponse(dashboard.goals_data(conn, today()))


@private
def get_forecast(request: Request, body: dict | None) -> Response:
    saving = int_param(request, "saving")
    rank = int_param(request, "rank")
    if saving < 0:
        raise BadRequest("saving can't be negative.")
    with db.connect() as conn:
        return JSONResponse(dashboard.forecast_data(conn, today(), saving, rank))


@private
def post_transaction(request: Request, body: dict | None) -> Response:
    """Save one income or expense (the quick-log buttons and the add form)."""
    transaction = transaction_from(body)
    with db.connect() as conn:
        try:
            saved = reports.save_transaction(conn, transaction)
        except ValueError as problem:
            raise BadRequest(str(problem)) from None
        return JSONResponse(dashboard.transaction_dict(saved), status_code=201)


@private
def post_transfer(request: Request, body: dict | None) -> Response:
    """Move money between two wallets."""
    move = Transfer(
        date=optional_date(body.get("date")),
        from_wallet=optional_text(body.get("from"), "from", 40) or "",
        to_wallet=optional_text(body.get("to"), "to", 40) or "",
        amount=whole_rupees(body.get("amount"), "amount"),
        note=optional_text(body.get("note"), "note"),
    )
    if not move.from_wallet or not move.to_wallet:
        raise BadRequest("Pick a wallet to move from and one to move to.")
    with db.connect() as conn:
        try:
            message = reports.transfer(conn, move)
        except ValueError as problem:
            raise BadRequest(str(problem)) from None
        return JSONResponse({"message": message}, status_code=201)


def build_web_app() -> Starlette:
    """The dashboard app: JSON endpoints under /api/, and the page from web/ for everything
    else."""
    routes = [
        Route("/health", health),
        Route("/api/login", login, methods=["POST"]),
        Route("/api/logout", logout, methods=["POST"]),
        Route("/api/session", session),
        Route("/api/today", get_today),
        Route("/api/wallets", get_wallets),
        Route("/api/month", get_month),
        Route("/api/year", get_year),
        Route("/api/goals", get_goals),
        Route("/api/forecast", get_forecast),
        Route("/api/transactions", post_transaction, methods=["POST"]),
        Route("/api/transfers", post_transfer, methods=["POST"]),
        Mount("/", StaticFiles(directory=WEB_DIR, html=True)),
    ]
    return Starlette(routes=routes)
