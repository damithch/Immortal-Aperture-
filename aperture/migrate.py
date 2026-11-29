"""Apply database migrations in order. Run with: python -m aperture.migrate"""

import sys
from pathlib import Path

import psycopg

from aperture import db
from aperture.config import ConfigError

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"


def pending_migrations(directory: Path, applied: set[str]) -> list[Path]:
    """Return the .sql files not applied yet, in filename order."""
    files = sorted(directory.glob("*.sql"), key=lambda path: path.name)
    return [path for path in files if path.stem not in applied]


def run_migrations(conn: psycopg.Connection, directory: Path = MIGRATIONS_DIR) -> list[str]:
    """Apply every pending migration and return the versions that were applied."""
    db.ensure_migrations_table(conn)
    done = []
    for path in pending_migrations(directory, db.applied_versions(conn)):
        db.apply_migration(conn, path.stem, path.read_text(encoding="utf-8"))
        print(f"Applied {path.stem}")
        done.append(path.stem)
    return done


def main() -> None:
    """Migrate the database in DATABASE_URL."""
    try:
        with db.connect(autocommit=True) as conn:
            print(f"Database host: {conn.info.host}")
            if not run_migrations(conn):
                print("Nothing to apply. The database is up to date.")
    except ConfigError as error:
        sys.exit(f"Error: {error}")


if __name__ == "__main__":
    main()
