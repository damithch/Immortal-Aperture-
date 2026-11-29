"""Database access. Every connection and all SQL queries live here."""

import psycopg
from psycopg.conninfo import conninfo_to_dict

from aperture.config import ConfigError, get_database_url

SECURE_SSL_MODES = {"require", "verify-ca", "verify-full"}


def require_ssl(url: str) -> None:
    """Raise ConfigError unless the connection string asks for an encrypted connection."""
    if conninfo_to_dict(url).get("sslmode") not in SECURE_SSL_MODES:
        raise ConfigError("The database URL must include sslmode=require.")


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
