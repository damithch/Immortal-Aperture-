"""Setup for integration tests, which use the Neon `test` branch only."""

import os
from collections.abc import Iterator

import psycopg
import pytest
from dotenv import dotenv_values, find_dotenv

from aperture import db
from aperture.migrate import run_migrations


@pytest.fixture(scope="session")
def migrated_test_database() -> None:
    """Refuse unsafe setups, then apply any missing migrations to the test database."""
    env = {**dotenv_values(find_dotenv()), **os.environ}
    test_url = (env.get("TEST_DATABASE_URL") or "").strip()
    app_url = (env.get("DATABASE_URL") or "").strip()
    if not test_url:
        pytest.skip("TEST_DATABASE_URL is not set")
    if not app_url or db.same_host(test_url, app_url):
        pytest.exit("Refusing to run: DATABASE_URL is missing or is the test database.", 1)

    with db.connect("TEST_DATABASE_URL", autocommit=True) as conn:
        run_migrations(conn)


@pytest.fixture
def conn(migrated_test_database: None) -> Iterator[psycopg.Connection]:
    """Give a test a connection whose changes are always undone afterwards."""
    with db.connect("TEST_DATABASE_URL") as connection:
        with connection.transaction(force_rollback=True):
            yield connection
