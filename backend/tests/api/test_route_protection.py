import re

import pytest
from sqlalchemy import select

from app.auth import service as auth_service
from app.auth.roles import Role
from app.db.models import AuditLogORM
from tests.api.route_inventory import OPEN_PATHS, api_routes, protected_endpoints, required_role
from tests.api.test_incidents_api import INCIDENT_PAYLOAD

ADMIN_ONLY = {
    ("POST", "/api/incidents"),
    ("POST", "/api/rules"),
    ("POST", "/api/incidents/{incident_id}/cases/import"),
    ("GET", "/api/audit"),
    ("GET", "/api/audit/export"),
}


def _concrete(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "x", path)


def test_every_route_requires_a_role_or_is_explicitly_open():
    unprotected = [route.path for route in api_routes() if route.path not in OPEN_PATHS and required_role(route) is None]

    assert unprotected == []


def test_the_open_list_names_only_routes_that_exist():
    assert OPEN_PATHS <= {route.path for route in api_routes()}


def test_the_admin_only_routes_are_exactly_the_writes():
    admin_only = {
        (method, route.path)
        for route in api_routes()
        if required_role(route) == Role.ADMIN
        for method in route.methods
    }

    assert admin_only == ADMIN_ONLY


@pytest.mark.parametrize(("method", "path"), sorted(protected_endpoints()))
def test_every_protected_route_refuses_a_request_without_a_session(anonymous_client, method, path):
    response = anonymous_client.request(method, _concrete(path))

    assert response.status_code == 401
    assert response.json()["detail"] == "not_authenticated"


def test_a_session_without_the_second_factor_is_refused(anonymous_client, session_factory):
    with session_factory() as db:
        user, _ = auth_service.create_user(db, "half@lab.example", Role.ADMIN)
        user.must_change_password = False
        token = auth_service.issue_session(db, user, mfa_verified=False)
        db.commit()

    response = anonymous_client.get("/api/incidents", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401
    assert response.json()["detail"] == "mfa_required"


def test_a_user_with_a_one_time_password_is_sent_to_change_it(anonymous_client, session_factory):
    with session_factory() as db:
        user, _ = auth_service.create_user(db, "new@lab.example", Role.ADMIN)
        user.totp_enabled = True
        token = auth_service.issue_session(db, user, mfa_verified=True)
        db.commit()

    response = anonymous_client.get("/api/incidents", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 403
    assert response.json()["detail"] == "password_change_required"


def test_a_reviewer_can_read_and_analyze_but_not_write(client, signed_in_token, session_factory):
    client.post("/api/incidents", json=INCIDENT_PAYLOAD)
    reviewer = {"Authorization": f"Bearer {signed_in_token('rev@lab.example', Role.REVIEWER)}"}

    assert client.get("/api/incidents", headers=reviewer).status_code == 200
    assert client.post("/api/incidents/INC-K-001/analyze", headers=reviewer).status_code == 200
    denied = client.post("/api/rules", json={}, headers=reviewer)

    assert denied.status_code == 403
    assert denied.json()["detail"] == "insufficient_role"
    with session_factory() as db:
        last = db.scalars(select(AuditLogORM).order_by(AuditLogORM.seq.desc()).limit(1)).one()
    assert (last.action, last.outcome, last.actor_email, last.target_id) == (
        "access.denied",
        "denied",
        "rev@lab.example",
        "POST /api/rules",
    )
