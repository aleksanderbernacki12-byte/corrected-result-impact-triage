"""Brings a database to the latest schema. The container runs this before
starting the API:

    python -m app.db.migrate
"""

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from app.db.session import DATABASE_URL, make_engine

ALEMBIC_INI = Path(__file__).resolve().parents[2] / "alembic.ini"


def alembic_config(database_url: str) -> Config:
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("sqlalchemy.url", database_url)
    return config


def migrate(database_url: str) -> None:
    config = alembic_config(database_url)
    table_names = set(inspect(make_engine(database_url)).get_table_names())
    # Databases from before migrations (e.g. the Docker demo volume) already
    # have the baseline tables; upgrading them from nothing would fail.
    if "incidents" in table_names and "alembic_version" not in table_names:
        command.stamp(config, "0001_baseline")
    command.upgrade(config, "head")


if __name__ == "__main__":
    migrate(DATABASE_URL)
