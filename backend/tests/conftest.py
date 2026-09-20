import os

# Must be set before app.db.session is imported anywhere (including
# transitively via app.main in tests/api/conftest.py): that module reads
# DATABASE_URL at import time to build its module-level `engine`, which
# app.main's lifespan hook then runs create_all() against. Without this, a
# real corrected_result_impact_triage.db file gets created as a side effect
# of running the test suite, even though every test overrides get_db to use
# its own isolated in-memory database.
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

import pytest
from sqlalchemy.orm import sessionmaker

from app.db import models as _models  # noqa: F401  (registers ORM tables on Base.metadata)
from app.db.session import Base, make_engine


@pytest.fixture()
def db_session():
    engine = make_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    session = session_factory()
    try:
        yield session
    finally:
        session.close()
