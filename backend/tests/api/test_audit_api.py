import csv
import io

from app.auth.roles import Role
from tests.api.conftest import ADMIN_EMAIL
from tests.api.test_incidents_api import INCIDENT_PAYLOAD


def test_the_audit_log_lists_newest_first_and_records_that_it_was_read(client):
    client.post("/api/incidents", json=INCIDENT_PAYLOAD)
    client.get("/api/incidents")

    first = client.get("/api/audit").json()
    second = client.get("/api/audit").json()

    assert [item["action"] for item in first["items"]] == ["incident.list", "incident.create"]
    assert second["items"][0]["action"] == "audit.view"
    assert second["items"][0]["actor_email"] == ADMIN_EMAIL
    assert first["total_count"] == 2 and first["total_pages"] == 1


def test_the_audit_log_can_be_filtered_by_action_and_actor(client, signed_in_token):
    client.post("/api/incidents", json=INCIDENT_PAYLOAD)
    reviewer = {"Authorization": f"Bearer {signed_in_token('rev@lab.example', Role.REVIEWER)}"}
    client.get("/api/incidents", headers=reviewer)

    by_action = client.get("/api/audit", params={"action": "incident.create"}).json()
    by_actor = client.get("/api/audit", params={"actor_email": "REV@lab.example"}).json()

    assert [item["action"] for item in by_action["items"]] == ["incident.create"]
    assert [item["action"] for item in by_actor["items"]] == ["incident.list"]


def test_the_audit_log_rejects_an_unsupported_page_size(client):
    assert client.get("/api/audit", params={"page_size": 7}).status_code == 422


def test_a_reviewer_cannot_read_the_audit_log(client, signed_in_token):
    reviewer = {"Authorization": f"Bearer {signed_in_token('rev@lab.example', Role.REVIEWER)}"}

    assert client.get("/api/audit", headers=reviewer).status_code == 403
    assert client.get("/api/audit/export", headers=reviewer).status_code == 403


def test_the_export_defuses_spreadsheet_formulas(client):
    client.post("/api/auth/login", json={"email": "=HYPERLINK(\"http://evil\")", "password": "x" * 12})

    response = client.get("/api/audit/export")

    assert response.status_code == 200
    assert response.headers["content-disposition"] == 'attachment; filename="audit_log.csv"'
    rows = list(csv.DictReader(io.StringIO(response.text)))
    login = next(row for row in rows if row["action"] == "auth.login")
    assert login["actor_email"] == "'=hyperlink(\"http://evil\")"
    assert rows[0]["seq"] == "1"
