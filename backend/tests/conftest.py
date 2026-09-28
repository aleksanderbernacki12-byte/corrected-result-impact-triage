import os

# Must be set before app.db.session is imported anywhere (including
# transitively via app.main in tests/api/conftest.py): that module reads
# DATABASE_URL at import time to build its module-level `engine`. Without
# this, a real corrected_result_impact_triage.db file gets created as a side
# effect of running the test suite, even though every test overrides get_db
# to use its own isolated database.
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from cryptography.fernet import Fernet

os.environ.setdefault("TOTP_ENCRYPTION_KEY", Fernet.generate_key().decode())

from dataclasses import dataclass
from datetime import datetime, timedelta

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


@dataclass
class FakeClock:
    now: datetime

    def advance(self, **delta: float) -> None:
        self.now += timedelta(**delta)


@pytest.fixture()
def clock(monkeypatch):
    fake = FakeClock(datetime(2026, 9, 28, 12, 0, 0))
    monkeypatch.setattr("app.auth.service.utcnow", lambda: fake.now)
    return fake
