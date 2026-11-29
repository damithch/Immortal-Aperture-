"""Unit tests for aperture.config."""

from pathlib import Path

import pytest

from aperture.config import ConfigError, get_database_url


@pytest.fixture
def no_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    """Start without DATABASE_URL, and undo anything load_dotenv sets during the test.

    Setting it before deleting makes monkeypatch remember it, so it is always restored.
    """
    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.delenv("DATABASE_URL")


def test_get_database_url_reads_env_var(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@example.neon.tech/db")

    assert (
        get_database_url(dotenv_path=tmp_path / ".env")
        == "postgresql://user:pass@example.neon.tech/db"
    )


def test_get_database_url_reads_dotenv_file(no_database_url: None, tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "DATABASE_URL=postgresql://demo:demo@example.neon.tech/aperture?sslmode=require\n",
        encoding="utf-8",
    )

    assert (
        get_database_url(dotenv_path=env_file)
        == "postgresql://demo:demo@example.neon.tech/aperture?sslmode=require"
    )


def test_get_database_url_raises_when_missing(no_database_url: None, tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="DATABASE_URL is not set"):
        get_database_url(dotenv_path=tmp_path / ".env")


@pytest.mark.parametrize("line", ["DATABASE_URL=", "DATABASE_URL='   '"])
def test_get_database_url_raises_when_blank(
    no_database_url: None, tmp_path: Path, line: str
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(line + "\n", encoding="utf-8")

    with pytest.raises(ConfigError, match="DATABASE_URL is not set"):
        get_database_url(dotenv_path=env_file)


def test_get_database_url_supports_custom_env_var(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("TEST_DATABASE_URL", "postgresql://test:test@example.neon.tech/db")

    assert (
        get_database_url("TEST_DATABASE_URL", dotenv_path=tmp_path / ".env")
        == "postgresql://test:test@example.neon.tech/db"
    )
