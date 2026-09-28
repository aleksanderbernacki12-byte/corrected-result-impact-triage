from alembic import context

from app.db import models as _models  # noqa: F401  (registers ORM tables on Base.metadata)
from app.db.session import DATABASE_URL, Base, make_engine

url = context.config.get_main_option("sqlalchemy.url") or DATABASE_URL

with make_engine(url).connect() as connection:
    # Batch mode: SQLite cannot ALTER most things in place.
    context.configure(connection=connection, target_metadata=Base.metadata, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()
