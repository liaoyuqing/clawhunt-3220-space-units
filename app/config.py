"""Runtime settings. All values come from environment variables only."""
from __future__ import annotations

import os
from dataclasses import dataclass


DEFAULT_DATABASE_URL = "sqlite+pysqlite:///./space_units.db"


@dataclass(frozen=True)
class Settings:
    """Process-wide settings resolved once from the environment."""

    database_url: str = DEFAULT_DATABASE_URL
    page_size_default: int = 20
    page_size_max: int = 100


def load_settings() -> Settings:
    """Read settings from the environment (DATABASE_URL is the only secret)."""
    return Settings(
        database_url=os.environ.get("DATABASE_URL", DEFAULT_DATABASE_URL),
        page_size_default=int(os.environ.get("PAGE_SIZE_DEFAULT", "20")),
        page_size_max=int(os.environ.get("PAGE_SIZE_MAX", "100")),
    )
