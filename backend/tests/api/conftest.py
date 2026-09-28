import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.auth.roles import Role
from app.db import models as _models  # noqa: F401  (registers ORM tables on Base.metadata)
from app.db.session import Base, get_db, make_engine
from app.main import app
from scripts.auth_helper import create_signed_in_user

ADMIN_EMAIL = "admin@lab.example"


@pytest.fixture()
def session_factory(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'api.db'}")
    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine)
    engine.dispose()


@pytest.fixture()
def anonymous_client(session_factory):
    def override_get_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def signed_in_token(session_factory):
    def issue(email: str, role: Role) -> str:
        with session_factory() as db:
            token = create_signed_in_user(db, email, role)
            db.commit()
        return token

    return issue


@pytest.fixture()
def client(anonymous_client, signed_in_token):
    anonymous_client.headers["Authorization"] = f"Bearer {signed_in_token(ADMIN_EMAIL, Role.ADMIN)}"
    return anonymous_client
