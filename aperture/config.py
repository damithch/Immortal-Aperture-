"""Configuration helpers for loading environment settings."""

import os
from pathlib import Path

from dotenv import load_dotenv


class ConfigError(RuntimeError):
    """Raised when required configuration is missing or empty."""


def get_database_url(
    env_var: str = "DATABASE_URL",
    *,
    dotenv_path: Path | None = None,
) -> str:
    """Load `.env` and return the Postgres connection string from `env_var`.

    Raises ConfigError with setup instructions if the variable is missing or blank.
    """
    if dotenv_path is not None:
        load_dotenv(dotenv_path=dotenv_path)
    else:
        load_dotenv()

    url = os.getenv(env_var, "").strip()
    if not url:
        raise ConfigError(
            f"{env_var} is not set. Copy .env.example to .env and set {env_var} "
            "to your Neon Postgres connection string."
        )
    return url
