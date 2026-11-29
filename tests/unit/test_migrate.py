"""Unit tests for the migration runner and connection checks (no database needed)."""

from pathlib import Path

import pytest

from aperture.config import ConfigError
from aperture.db import require_ssl
from aperture.migrate import MIGRATIONS_DIR, pending_migrations


def test_pending_migrations_are_in_filename_order(tmp_path: Path) -> None:
    for name in ("010_c.sql", "002_b.sql", "001_a.sql", "notes.txt"):
        (tmp_path / name).touch()

    names = [path.name for path in pending_migrations(tmp_path, set())]

    assert names == ["001_a.sql", "002_b.sql", "010_c.sql"]


def test_pending_migrations_skips_applied(tmp_path: Path) -> None:
    for name in ("001_a.sql", "002_b.sql"):
        (tmp_path / name).touch()

    assert [path.stem for path in pending_migrations(tmp_path, {"001_a"})] == ["002_b"]
    assert pending_migrations(tmp_path, {"001_a", "002_b"}) == []


def test_first_migration_exists() -> None:
    assert (MIGRATIONS_DIR / "001_init.sql").is_file()


def test_require_ssl_accepts_sslmode_require() -> None:
    require_ssl("postgresql://user:pass@example.neon.tech/db?sslmode=require")


@pytest.mark.parametrize("query", ["", "?sslmode=disable", "?sslmode=prefer"])
def test_require_ssl_rejects_insecure_urls(query: str) -> None:
    with pytest.raises(ConfigError, match="sslmode=require"):
        require_ssl(f"postgresql://user:pass@example.neon.tech/db{query}")
