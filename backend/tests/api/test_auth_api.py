import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.auth import service as auth_service
from app.auth.roles import Role
from app.db.models import AuditLogORM
from app.main import app
from tests.auth_helpers import code_at

EMAIL = "rita@lab.example"


@pytest.fixture()
def one_time_password(session_factory):
    with session_factory() as db:
        _, password = auth_service.create_user(db, EMAIL, Role.REVIEWER)
        db.commit()
    return password


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _login(client, password: str) -> dict:
    response = client.post("/api/auth/login", json={"email": EMAIL, "password": password})
    assert response.status_code == 200, response.text
    return response.json()


def _enroll_and_verify(client, token: str, clock) -> str:
    secret = client.post("/api/auth/mfa/enroll", headers=_bearer(token)).json()["secret"]
    response = client.post("/api/auth/mfa", headers=_bearer(token), json={"code": code_at(secret, clock.now)})
    assert response.status_code == 200, response.text
    return secret


def _actions(session_factory) -> list[tuple[str, str]]:
    with session_factory() as db:
        return [(row.action, row.outcome) for row in db.scalars(select(AuditLogORM).order_by(AuditLogORM.seq))]


def test_the_api_refuses_to_start_without_an_encryption_key(monkeypatch):
    monkeypatch.delenv("TOTP_ENCRYPTION_KEY")

    with pytest.raises(RuntimeError, match="TOTP_ENCRYPTION_KEY"):
        with TestClient(app):
            pass


def test_first_login_goes_through_enrollment_then_a_password_change(anonymous_client, one_time_password, clock):
    login = _login(anonymous_client, one_time_password)
    assert login["next_step"] == "enroll"
    token = login["token"]

    enrollment = anonymous_client.post("/api/auth/mfa/enroll", headers=_bearer(token)).json()
    assert enrollment["provisioning_uri"].startswith("otpauth://totp/")
    assert enrollment["secret"] in enrollment["provisioning_uri"]

    verified = anonymous_client.post(
        "/api/auth/mfa", headers=_bearer(token), json={"code": code_at(enrollment["secret"], clock.now)}
    ).json()
    assert verified == {
        "email": EMAIL,
        "role": "reviewer",
        "mfa_verified": True,
        "must_change_password": True,
        "totp_enabled": True,
    }

    changed = anonymous_client.post(
        "/api/auth/password",
        headers=_bearer(token),
        json={"current_password": one_time_password, "new_password": "a-much-longer-password"},
    )
    assert changed.status_code == 200
    assert changed.json()["must_change_password"] is False


def test_a_second_login_asks_for_a_code_instead_of_enrollment(anonymous_client, one_time_password, clock):
    _enroll_and_verify(anonymous_client, _login(anonymous_client, one_time_password)["token"], clock)

    assert _login(anonymous_client, one_time_password)["next_step"] == "mfa"


def test_unknown_email_and_wrong_password_get_the_same_answer(anonymous_client, one_time_password):
    unknown = anonymous_client.post("/api/auth/login", json={"email": "nobody@lab.example", "password": "x" * 12})
    wrong = anonymous_client.post("/api/auth/login", json={"email": EMAIL, "password": "x" * 12})

    assert unknown.status_code == wrong.status_code == 401
    assert unknown.json() == wrong.json()


def test_login_attempts_are_audited_including_the_lockout(anonymous_client, one_time_password, session_factory):
    for _ in range(5):
        anonymous_client.post("/api/auth/login", json={"email": EMAIL, "password": "x" * 12})

    assert _actions(session_factory) == [("auth.login", "denied")] * 5 + [("auth.locked", "denied")]


def test_a_locked_account_is_refused_with_the_usual_answer(anonymous_client, one_time_password, clock):
    for _ in range(5):
        anonymous_client.post("/api/auth/login", json={"email": EMAIL, "password": "x" * 12})

    response = anonymous_client.post("/api/auth/login", json={"email": EMAIL, "password": one_time_password})

    assert response.status_code == 401
    clock.advance(minutes=15)
    assert anonymous_client.post("/api/auth/login", json={"email": EMAIL, "password": one_time_password}).status_code == 200


def test_a_wrong_code_is_a_422_and_a_locked_account_a_429(anonymous_client, one_time_password, clock):
    token = _login(anonymous_client, one_time_password)["token"]
    anonymous_client.post("/api/auth/mfa/enroll", headers=_bearer(token))

    statuses = [
        anonymous_client.post("/api/auth/mfa", headers=_bearer(token), json={"code": "000000"}).status_code
        for _ in range(6)
    ]

    assert statuses == [422, 422, 422, 422, 422, 429]


def test_a_code_cannot_be_replayed(anonymous_client, one_time_password, clock):
    first_token = _login(anonymous_client, one_time_password)["token"]
    secret = _enroll_and_verify(anonymous_client, first_token, clock)
    second_token = _login(anonymous_client, one_time_password)["token"]

    response = anonymous_client.post(
        "/api/auth/mfa", headers=_bearer(second_token), json={"code": code_at(secret, clock.now)}
    )

    assert response.status_code == 422


def test_enrollment_is_refused_once_totp_is_set_up(anonymous_client, one_time_password, clock):
    token = _login(anonymous_client, one_time_password)["token"]
    _enroll_and_verify(anonymous_client, token, clock)

    assert anonymous_client.post("/api/auth/mfa/enroll", headers=_bearer(token)).status_code == 409


def test_a_password_change_needs_the_second_factor_first(anonymous_client, one_time_password):
    token = _login(anonymous_client, one_time_password)["token"]

    response = anonymous_client.post(
        "/api/auth/password",
        headers=_bearer(token),
        json={"current_password": one_time_password, "new_password": "a-much-longer-password"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "mfa_required"


def test_a_too_short_password_is_refused_with_a_readable_message(anonymous_client, one_time_password, clock):
    token = _login(anonymous_client, one_time_password)["token"]
    _enroll_and_verify(anonymous_client, token, clock)

    response = anonymous_client.post(
        "/api/auth/password", headers=_bearer(token), json={"current_password": one_time_password, "new_password": "short"}
    )

    assert response.status_code == 422
    assert response.json()["detail"] == "The new password must be at least 12 characters."


def test_logout_revokes_the_session(anonymous_client, one_time_password):
    token = _login(anonymous_client, one_time_password)["token"]

    assert anonymous_client.post("/api/auth/logout", headers=_bearer(token)).status_code == 204
    assert anonymous_client.get("/api/auth/me", headers=_bearer(token)).status_code == 401


def test_me_without_a_token_is_a_401(anonymous_client):
    assert anonymous_client.get("/api/auth/me").status_code == 401


def test_the_client_ip_is_taken_from_the_last_forwarded_for_entry(anonymous_client, one_time_password, session_factory):
    anonymous_client.post(
        "/api/auth/login",
        json={"email": EMAIL, "password": one_time_password},
        headers={"X-Forwarded-For": "203.0.113.9, 198.51.100.4"},
    )

    with session_factory() as db:
        assert db.scalar(select(AuditLogORM.ip)) == "198.51.100.4"
