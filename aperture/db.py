"""Database access. Every connection and all SQL queries live here."""

from datetime import date

import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import class_row

from aperture.config import ConfigError, get_database_url
from aperture.models import (
    BalanceSnapshot,
    Bill,
    BudgetSettings,
    ForecastEntry,
    Rank,
    Transaction,
    Transfer,
    Wallet,
    normalize_category,
    normalize_name,
    normalize_project,
)

SECURE_SSL_MODES = {"require", "verify-ca", "verify-full"}


def require_ssl(url: str) -> None:
    """Raise ConfigError unless the connection string asks for an encrypted connection."""
    if conninfo_to_dict(url).get("sslmode") not in SECURE_SSL_MODES:
        raise ConfigError("The database URL must include sslmode=require.")


def same_host(url_a: str, url_b: str) -> bool:
    """Return True if both URLs use the same Neon host, pooled or not."""
    hosts = [str(conninfo_to_dict(url).get("host", "")).lower() for url in (url_a, url_b)]
    return hosts[0].replace("-pooler", "", 1) == hosts[1].replace("-pooler", "", 1)


def connect(env_var: str = "DATABASE_URL", *, autocommit: bool = False) -> psycopg.Connection:
    """Open an encrypted connection to the database named by `env_var`.

    Use it as `with connect() as conn:` so it commits or rolls back, then closes.
    """
    url = get_database_url(env_var)
    require_ssl(url)
    return psycopg.connect(url, autocommit=autocommit)


def ensure_migrations_table(conn: psycopg.Connection) -> None:
    """Create the table that records applied migrations, if it isn't there yet."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
          version     TEXT PRIMARY KEY,
          applied_at  TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )


def applied_versions(conn: psycopg.Connection) -> set[str]:
    """Return the versions of all migrations already applied."""
    return {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}


def apply_migration(conn: psycopg.Connection, version: str, sql: str) -> None:
    """Run one migration and record it, in a single transaction (all or nothing).

    `conn` must be in autocommit mode, so this is a real transaction of its own.
    """
    with conn.transaction():
        conn.execute(sql)
        conn.execute("INSERT INTO schema_migrations (version) VALUES (%s)", (version,))


def insert_transaction(conn: psycopg.Connection, transaction: Transaction) -> Transaction:
    """Save a transaction and return it as stored, including its new id.

    `transaction.wallet` is a wallet name; it must exist (check with get_wallet first).
    """
    with conn.cursor(row_factory=class_row(Transaction)) as cur:
        cur.execute(
            """
            WITH t AS (
              INSERT INTO transactions
                (date, amount, type, category, kind, engine, note, wallet_id, from_parents,
                 project)
              VALUES (%s, %s, %s, %s, %s, %s, %s,
                      (SELECT id FROM wallets WHERE name = %s), %s, %s)
              RETURNING *
            )
            SELECT t.id, t.date, t.amount, t.type, t.category, t.kind, t.engine, t.note,
                   w.name AS wallet, t.from_parents, t.project
            FROM t LEFT JOIN wallets w ON w.id = t.wallet_id
            """,
            (
                transaction.date,
                transaction.amount,
                transaction.type,
                normalize_category(transaction.category),
                transaction.kind,
                transaction.engine,
                transaction.note,
                None if transaction.wallet is None else normalize_name(transaction.wallet),
                transaction.from_parents,
                normalize_project(transaction.project),
            ),
        )
        return cur.fetchone()


def list_transactions(conn: psycopg.Connection, start: date, end: date) -> list[Transaction]:
    """Return transactions from `start` to `end` (both included), oldest first."""
    with conn.cursor(row_factory=class_row(Transaction)) as cur:
        cur.execute(
            """
            SELECT t.id, t.date, t.amount, t.type, t.category, t.kind, t.engine, t.note,
                   w.name AS wallet, t.from_parents, t.project
            FROM transactions t LEFT JOIN wallets w ON w.id = t.wallet_id
            WHERE t.date BETWEEN %s AND %s
            ORDER BY t.date, t.id
            """,
            (start, end),
        )
        return cur.fetchall()


def first_transaction_date(conn: psycopg.Connection) -> date | None:
    """Return the date of the earliest transaction, or None if there are none."""
    return conn.execute("SELECT min(date) FROM transactions").fetchone()[0]


def insert_balance(conn: psycopg.Connection, snapshot: BalanceSnapshot) -> None:
    """Save a balance snapshot."""
    conn.execute(
        "INSERT INTO balance_snapshots (date, amount) VALUES (%s, %s)",
        (snapshot.date, snapshot.amount),
    )


def latest_balance(conn: psycopg.Connection, day: date) -> BalanceSnapshot | None:
    """Return the newest snapshot on or before `day`, or None if there isn't one."""
    with conn.cursor(row_factory=class_row(BalanceSnapshot)) as cur:
        cur.execute(
            """
            SELECT date, amount FROM balance_snapshots
            WHERE date <= %s
            ORDER BY date DESC, id DESC
            LIMIT 1
            """,
            (day,),
        )
        return cur.fetchone()


def save_budget_settings(conn: psycopg.Connection, settings: BudgetSettings) -> None:
    """Save the budget settings, replacing any earlier ones (there is only one row)."""
    conn.execute(
        """
        INSERT INTO budget_settings (id, monthly_income, savings_target, next_income_date)
        VALUES (1, %s, %s, %s)
        ON CONFLICT (id) DO UPDATE SET
          monthly_income = EXCLUDED.monthly_income,
          savings_target = EXCLUDED.savings_target,
          next_income_date = EXCLUDED.next_income_date
        """,
        (settings.monthly_income, settings.savings_target, settings.next_income_date),
    )


def get_budget_settings(conn: psycopg.Connection) -> BudgetSettings | None:
    """Return the budget settings, or None if they haven't been set."""
    with conn.cursor(row_factory=class_row(BudgetSettings)) as cur:
        cur.execute("SELECT monthly_income, savings_target, next_income_date FROM budget_settings")
        return cur.fetchone()


def insert_bill(conn: psycopg.Connection, bill: Bill) -> None:
    """Save a monthly bill."""
    conn.execute(
        "INSERT INTO fixed_bills (name, amount, due_day) VALUES (%s, %s, %s)",
        (bill.name, bill.amount, bill.due_day),
    )


def list_active_bills(conn: psycopg.Connection) -> list[Bill]:
    """Return the bills that are still active."""
    with conn.cursor(row_factory=class_row(Bill)) as cur:
        cur.execute(
            "SELECT name, amount, due_day FROM fixed_bills WHERE active ORDER BY due_day, id"
        )
        return cur.fetchall()


def earliest_balance(conn: psycopg.Connection) -> BalanceSnapshot | None:
    """Return the first balance snapshot ever saved, or None if there isn't one."""
    with conn.cursor(row_factory=class_row(BalanceSnapshot)) as cur:
        cur.execute("SELECT date, amount FROM balance_snapshots ORDER BY date, id LIMIT 1")
        return cur.fetchone()


def save_rank(conn: psycopg.Connection, rank: Rank) -> None:
    """Save a rank, replacing any earlier rank with the same number."""
    conn.execute(
        """
        INSERT INTO ranks (rank, name, target, deadline, kind)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (rank) DO UPDATE SET
          name = EXCLUDED.name,
          target = EXCLUDED.target,
          deadline = EXCLUDED.deadline,
          kind = EXCLUDED.kind
        """,
        (rank.rank, rank.name, rank.target, rank.deadline, rank.kind),
    )


def list_ranks(conn: psycopg.Connection) -> list[Rank]:
    """Return every rank, lowest number first."""
    with conn.cursor(row_factory=class_row(Rank)) as cur:
        cur.execute("SELECT rank, name, target, deadline, kind FROM ranks ORDER BY rank")
        return cur.fetchall()


def get_assumption(conn: psycopg.Connection, key: str) -> float | None:
    """Return one assumption (like annual_return), or None if it hasn't been set."""
    row = conn.execute("SELECT value FROM assumptions WHERE key = %s", (key,)).fetchone()
    return None if row is None else row[0]


def insert_forecast(conn: psycopg.Connection, entry: ForecastEntry) -> None:
    """Save a saving prediction for one month."""
    conn.execute(
        """
        INSERT INTO forecast_log (made_on, for_month, predicted_saving, actual_saving)
        VALUES (%s, %s, %s, %s)
        """,
        (entry.made_on, entry.for_month, entry.predicted_saving, entry.actual_saving),
    )


def list_forecasts(conn: psycopg.Connection) -> list[ForecastEntry]:
    """Return every prediction, oldest month first."""
    with conn.cursor(row_factory=class_row(ForecastEntry)) as cur:
        cur.execute(
            """
            SELECT id, made_on, for_month, predicted_saving, actual_saving
            FROM forecast_log
            ORDER BY for_month, id
            """
        )
        return cur.fetchall()


def fill_actual_saving(conn: psycopg.Connection, for_month: date, actual: int) -> None:
    """Fill in the actual saving for a month's predictions that don't have one yet."""
    conn.execute(
        """
        UPDATE forecast_log SET actual_saving = %s
        WHERE for_month = %s AND actual_saving IS NULL
        """,
        (actual, for_month),
    )


def insert_wallet(conn: psycopg.Connection, wallet: Wallet) -> Wallet:
    """Save a new wallet. The first wallet ever saved becomes the default one."""
    if wallet.is_default:
        conn.execute("UPDATE wallets SET is_default = false WHERE is_default")
    with conn.cursor(row_factory=class_row(Wallet)) as cur:
        cur.execute(
            """
            INSERT INTO wallets (name, kind, opening_balance, opened_on, is_default)
            VALUES (%s, %s, %s, %s, %s OR NOT EXISTS (SELECT 1 FROM wallets))
            RETURNING id, name, kind, opening_balance, opened_on, is_default
            """,
            (
                normalize_name(wallet.name),
                wallet.kind,
                wallet.opening_balance,
                wallet.opened_on,
                wallet.is_default,
            ),
        )
        return cur.fetchone()


def list_wallets(conn: psycopg.Connection) -> list[Wallet]:
    """Return every wallet, default first, then in the order they were added."""
    with conn.cursor(row_factory=class_row(Wallet)) as cur:
        cur.execute(
            """
            SELECT id, name, kind, opening_balance, opened_on, is_default
            FROM wallets ORDER BY is_default DESC, id
            """
        )
        return cur.fetchall()


def get_wallet(conn: psycopg.Connection, name: str) -> Wallet | None:
    """Return the wallet with this name, or None if there isn't one."""
    with conn.cursor(row_factory=class_row(Wallet)) as cur:
        cur.execute(
            """
            SELECT id, name, kind, opening_balance, opened_on, is_default
            FROM wallets WHERE name = %s
            """,
            (normalize_name(name),),
        )
        return cur.fetchone()


def default_wallet(conn: psycopg.Connection) -> Wallet | None:
    """Return the default wallet, or None if there are no wallets."""
    with conn.cursor(row_factory=class_row(Wallet)) as cur:
        cur.execute(
            """
            SELECT id, name, kind, opening_balance, opened_on, is_default
            FROM wallets WHERE is_default
            """
        )
        return cur.fetchone()


def insert_transfer(conn: psycopg.Connection, transfer: Transfer) -> None:
    """Save a transfer between two existing wallets (check both with get_wallet first)."""
    conn.execute(
        """
        INSERT INTO transfers (date, from_wallet_id, to_wallet_id, amount, note)
        VALUES (%s, (SELECT id FROM wallets WHERE name = %s),
                (SELECT id FROM wallets WHERE name = %s), %s, %s)
        """,
        (
            transfer.date,
            normalize_name(transfer.from_wallet),
            normalize_name(transfer.to_wallet),
            transfer.amount,
            transfer.note,
        ),
    )


def list_transfers(conn: psycopg.Connection, start: date, end: date) -> list[Transfer]:
    """Return transfers from `start` to `end` (both included), oldest first."""
    with conn.cursor(row_factory=class_row(Transfer)) as cur:
        cur.execute(
            """
            SELECT t.id, t.date, f.name AS from_wallet, w.name AS to_wallet, t.amount, t.note
            FROM transfers t
            JOIN wallets f ON f.id = t.from_wallet_id
            JOIN wallets w ON w.id = t.to_wallet_id
            WHERE t.date BETWEEN %s AND %s
            ORDER BY t.date, t.id
            """,
            (start, end),
        )
        return cur.fetchall()
