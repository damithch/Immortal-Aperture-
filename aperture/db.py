"""Database access. Every connection and all SQL queries live here."""

from datetime import date

import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import class_row

from aperture.config import ConfigError, get_database_url
from aperture.models import Transaction, normalize_category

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
    """Save a transaction and return it as stored, including its new id."""
    with conn.cursor(row_factory=class_row(Transaction)) as cur:
        cur.execute(
            """
            INSERT INTO transactions (date, amount, type, category, kind, engine, note)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING id, date, amount, type, category, kind, engine, note
            """,
            (
                transaction.date,
                transaction.amount,
                transaction.type,
                normalize_category(transaction.category),
                transaction.kind,
                transaction.engine,
                transaction.note,
            ),
        )
        return cur.fetchone()


def list_transactions(conn: psycopg.Connection, start: date, end: date) -> list[Transaction]:
    """Return transactions from `start` to `end` (both included), oldest first."""
    with conn.cursor(row_factory=class_row(Transaction)) as cur:
        cur.execute(
            """
            SELECT id, date, amount, type, category, kind, engine, note
            FROM transactions
            WHERE date BETWEEN %s AND %s
            ORDER BY date, id
            """,
            (start, end),
        )
        return cur.fetchall()
