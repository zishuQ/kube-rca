from __future__ import annotations

import asyncio
from pathlib import Path

from alembic import command
from alembic.config import Config


def _upgrade(database_url: str) -> None:
    root = Path(__file__).resolve().parents[3]
    config_path = root / "alembic.ini"
    migrations_path = root / "migrations"
    if not config_path.is_file():
        root = Path.cwd()
        config_path = root / "alembic.ini"
        migrations_path = root / "migrations"
    config = Config(str(config_path))
    config.set_main_option("script_location", str(migrations_path))
    config.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(config, "head")


async def upgrade(database_url: str) -> None:
    await asyncio.to_thread(_upgrade, database_url)
