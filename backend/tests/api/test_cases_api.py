import io

from tests.api.test_incidents_api import INCIDENT_PAYLOAD

CSV_CONTENT = (
    "case_id,timestamp,analyte,original_value,unit,instrument_id,method_id,historical_rule_id,historical_output\n"
    "P001,2026-01-10T10:10:00Z,K,4.4,mmol/L,ANALYZER-7,METHOD-K-01,RULE-K-V3,ROUTINE\n"
    "P002,2026-01-10T10:12:00Z,K,5.2,mmol/L,ANALYZER-7,METHOD-K-01,RULE-K-V3,HIGH\n"
)


def test_import_cases_csv_creates_cases_for_the_incident(client):
    client.post("/api/incidents", json=INCIDENT_PAYLOAD)

    response = client.post(
        "/api/incidents/INC-K-001/cases/import",
        files={"file": ("cases.csv", io.BytesIO(CSV_CONTENT.encode()), "text/csv")},
    )

    assert response.status_code == 201
    body = response.json()
    assert len(body) == 2
    assert {case["id"] for case in body} == {"P001", "P002"}
    assert all(case["incident_id"] == "INC-K-001" for case in body)


def test_import_cases_csv_returns_404_when_incident_missing(client):
    response = client.post(
        "/api/incidents/does-not-exist/cases/import",
        files={"file": ("cases.csv", io.BytesIO(CSV_CONTENT.encode()), "text/csv")},
    )

    assert response.status_code == 404


def test_list_cases_for_incident_returns_the_imported_cases(client):
    client.post("/api/incidents", json=INCIDENT_PAYLOAD)
    client.post(
        "/api/incidents/INC-K-001/cases/import",
        files={"file": ("cases.csv", io.BytesIO(CSV_CONTENT.encode()), "text/csv")},
    )

    response = client.get("/api/incidents/INC-K-001/cases")

    assert response.status_code == 200
    body = response.json()
    assert {case["id"] for case in body} == {"P001", "P002"}


def test_list_cases_for_incident_returns_404_when_incident_missing(client):
    response = client.get("/api/incidents/does-not-exist/cases")

    assert response.status_code == 404


def test_get_case_returns_the_case(client):
    client.post("/api/incidents", json=INCIDENT_PAYLOAD)
    client.post(
        "/api/incidents/INC-K-001/cases/import",
        files={"file": ("cases.csv", io.BytesIO(CSV_CONTENT.encode()), "text/csv")},
    )

    response = client.get("/api/cases/P001")

    assert response.status_code == 200
    assert response.json()["original_value"] == 4.4


def test_get_case_returns_404_when_missing(client):
    response = client.get("/api/cases/does-not-exist")

    assert response.status_code == 404
