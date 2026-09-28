import io

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.audit import service as audit_service
from app.db.models import AuditLogORM
from app.main import app
from tests.api.conftest import ADMIN_EMAIL
from tests.api.route_inventory import protected_endpoints
from tests.api.test_analysis_api import DEMO_CSV, _seed_demo_incident
from tests.api.test_incidents_api import INCIDENT_PAYLOAD
from tests.api.test_rules_api import RULE_PAYLOAD

# (method, route template, concrete url, expected action)
READ_AND_ANALYZE_ROUTES = [
    ("GET", "/api/incidents", "/api/incidents", "incident.list"),
    ("GET", "/api/incidents/{incident_id}", "/api/incidents/INC-K-001", "incident.view"),
    ("GET", "/api/rules", "/api/rules", "rule.list"),
    ("GET", "/api/rules/{rule_id}", "/api/rules/RULE-K-V3", "rule.view"),
    ("GET", "/api/incidents/{incident_id}/cases", "/api/incidents/INC-K-001/cases", "case.list"),
    ("GET", "/api/incidents/{incident_id}/cases/page", "/api/incidents/INC-K-001/cases/page", "case.list"),
    ("GET", "/api/incidents/{incident_id}/cases/{case_id}", "/api/incidents/INC-K-001/cases/A", "case.view"),
    ("POST", "/api/incidents/{incident_id}/analyze", "/api/incidents/INC-K-001/analyze", "analysis.run"),
    (
        "POST",
        "/api/incidents/{incident_id}/cases/{case_id}/analyze",
        "/api/incidents/INC-K-001/cases/A/analyze",
        "analysis.run",
    ),
    ("GET", "/api/incidents/{incident_id}/results", "/api/incidents/INC-K-001/results", "result.list"),
    ("GET", "/api/incidents/{incident_id}/results/export", "/api/incidents/INC-K-001/results/export", "result.export"),
    ("GET", "/api/incidents/{incident_id}/cases/{case_id}/result", "/api/incidents/INC-K-001/cases/A/result", "result.view"),
    (
        "GET",
        "/api/incidents/{incident_id}/cases/{case_id}/results",
        "/api/incidents/INC-K-001/cases/A/results",
        "result.history",
    ),
    ("GET", "/api/results/{result_id}/evidence", "/api/results/{result_id}/evidence", "evidence.view"),
]
WRITE_ROUTES = {
    ("POST", "/api/incidents"),
    ("POST", "/api/rules"),
    ("POST", "/api/incidents/{incident_id}/cases/import"),
}
# Covered by tests/api/test_audit_api.py.
AUDIT_ROUTES = {("GET", "/api/audit"), ("GET", "/api/audit/export")}


def _last_seq(session_factory) -> int:
    with session_factory() as db:
        return db.scalar(select(func.max(AuditLogORM.seq))) or 0


def _rows_after(session_factory, seq: int) -> list[AuditLogORM]:
    with session_factory() as db:
        return list(db.scalars(select(AuditLogORM).where(AuditLogORM.seq > seq).order_by(AuditLogORM.seq)))


def test_every_protected_route_has_an_audit_test():
    tested = {(method, template) for method, template, _, _ in READ_AND_ANALYZE_ROUTES} | WRITE_ROUTES | AUDIT_ROUTES

    assert tested == protected_endpoints()


@pytest.mark.parametrize(("method", "template", "url", "action"), READ_AND_ANALYZE_ROUTES)
def test_each_read_and_analysis_route_writes_exactly_one_audit_row(client, session_factory, method, template, url, action):
    _seed_demo_incident(client)
    client.post("/api/incidents/INC-K-001/analyze")
    result_id = client.get("/api/incidents/INC-K-001/cases/A/result").json()["id"]
    before = _last_seq(session_factory)

    response = client.request(method, url.format(result_id=result_id))

    assert response.status_code == 200, response.text
    rows = _rows_after(session_factory, before)
    assert [(row.action, row.outcome, row.actor_email) for row in rows] == [(action, "success", ADMIN_EMAIL)]


def test_creating_an_incident_and_a_rule_is_audited(client, session_factory):
    client.post("/api/incidents", json=INCIDENT_PAYLOAD)
    client.post("/api/rules", json=RULE_PAYLOAD)

    rows = _rows_after(session_factory, 0)

    assert [(row.action, row.target_type, row.target_id) for row in rows] == [
        ("incident.create", "incident", "INC-K-001"),
        ("rule.create", "rule", "RULE-K-V3"),
    ]


def test_an_import_is_audited_with_the_file_hash_and_row_count(client, session_factory):
    client.post("/api/incidents", json=INCIDENT_PAYLOAD)
    before = _last_seq(session_factory)

    client.post(
        "/api/incidents/INC-K-001/cases/import",
        files={"file": ("cases.csv", io.BytesIO(DEMO_CSV.encode()), "text/csv")},
    )

    [row] = _rows_after(session_factory, before)
    assert (row.action, row.outcome, row.target_id) == ("import.cases", "success", "INC-K-001")
    assert row.details["rows"] == 4
    assert len(row.details["file_sha256"]) == 64
    assert row.details["file_name"] == "cases.csv"


def test_a_rejected_import_is_audited_as_an_error_and_imports_nothing(client, session_factory):
    client.post("/api/incidents", json=INCIDENT_PAYLOAD)
    before = _last_seq(session_factory)

    response = client.post(
        "/api/incidents/INC-K-001/cases/import",
        files={"file": ("bad.csv", io.BytesIO(b"case_id\nA\n"), "text/csv")},
    )

    assert response.status_code == 422
    [row] = _rows_after(session_factory, before)
    assert (row.action, row.outcome) == ("import.cases", "error")
    assert row.details["status"] == 422
    assert client.get("/api/incidents/INC-K-001/cases").json() == []


def test_a_change_that_rolls_back_leaves_no_audit_row(client, session_factory):
    client.post("/api/incidents", json=INCIDENT_PAYLOAD)
    before = _last_seq(session_factory)
    failing_client = TestClient(app, raise_server_exceptions=False)
    failing_client.headers.update(client.headers)

    response = failing_client.post("/api/incidents", json=INCIDENT_PAYLOAD)

    assert response.status_code == 500
    assert _rows_after(session_factory, before) == []


def test_a_request_fails_when_its_audit_row_cannot_be_written(client, monkeypatch):
    def unavailable(*_args, **_kwargs):
        raise RuntimeError("audit store unavailable")

    failing_client = TestClient(app, raise_server_exceptions=False)
    failing_client.headers.update(client.headers)
    monkeypatch.setattr(audit_service, "record", unavailable)

    response = failing_client.post("/api/incidents", json=INCIDENT_PAYLOAD)

    monkeypatch.undo()
    assert response.status_code == 500
    assert client.get("/api/incidents").json() == []
