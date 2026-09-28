import sqlite3
from pathlib import Path

from sqlalchemy import Engine


def create_snapshot(engine: Engine, target: Path) -> None:
    """Copies the database to target with SQLite's backup API in a single
    step, which holds a read lock for the whole copy: no write can commit
    halfway, so the copy is one point in time. It uses its own plain
    connection because the engine's connections start with BEGIN IMMEDIATE,
    and a backup from a connection holding a write transaction never runs."""
    # Read-only: a backup must never create the live database when it is missing.
    source = sqlite3.connect(f"file:{engine.url.database}?mode=ro", uri=True)
    destination = sqlite3.connect(target)
    try:
        source.backup(destination, pages=-1)
    finally:
        destination.close()
        source.close()
