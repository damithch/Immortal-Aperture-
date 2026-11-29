"""Unit tests for aperture.config."""

from pathlib import Path

import pytest

from aperture.config import ConfigError, get_database_url


def test_get_database_url_reads_env_var(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@example.neon.tech/db")

    assert (
        get_database_url(dotenv_path=tmp_path / ".env")
        == "postgresql://user:pass@example.neon.tech/db"
    )


def test_get_database_url_reads_dotenv_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text(
        "DATABASE_URL=postgresql://demo:demo@example.neon.tech/aperture?sslmode=require\n",
        encoding="utf-8",
    )

    assert (
        get_database_url(dotenv_path=env_file)
        == "postgresql://demo:demo@example.neon.tech/aperture?sslmode=require"
    )


def test_get_database_url_raises_when_missing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(ConfigError, match="DATABASE_URL is not set"):
        get_database_url(dotenv_path=tmp_path / ".env")


def test_get_database_url_supports_custom_env_var(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("TEST_DATABASE_URL", "postgresql://test:test@example.neon.tech/db")

    assert (
        get_database_url("TEST_DATABASE_URL", dotenv_path=tmp_path / ".env")
        == "postgresql://test:test@example.neon.tech/db"
    )
