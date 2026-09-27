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

    response = client.get("/api/incidents/INC-K-001/cases/P001")

    assert response.status_code == 200
    assert response.json()["original_value"] == 4.4


def test_get_case_returns_404_when_missing(client):
    response = client.get("/api/incidents/INC-K-001/cases/does-not-exist")

    assert response.status_code == 404


# --- Gate 31 section 1: paginated case list --------------------------------

BIG_CSV_HEADER = "case_id,timestamp,analyte,original_value,unit,instrument_id,method_id,historical_rule_id,historical_output\n"
RULE_PAYLOAD_FOR_PAGINATION = {
    "id": "RULE-K-V3",
    "version": "3",
    "valid_from": "2025-01-01T00:00:00Z",
    "unit": "mmol/L",
    "definition": {
        "type": "interval",
        "field": "potassium",
        "bands": [
            {"label": "LOW", "min": None, "max": 3.5, "max_inclusive": False},
            {"label": "ROUTINE", "min": 3.5, "min_inclusive": True, "max": 5.0, "max_inclusive": True},
            {"label": "HIGH", "min": 5.0, "min_inclusive": False, "max": 6.0, "max_inclusive": False},
            {"label": "CRITICAL", "min": 6.0, "min_inclusive": True, "max": None},
        ],
    },
}


def _seed_paginated_incident(client, total: int = 120):
    client.post("/api/incidents", json=INCIDENT_PAYLOAD)
    client.post("/api/rules", json=RULE_PAYLOAD_FOR_PAGINATION)
    rows = "".join(
        f"P{i:04d},2026-01-10T10:10:00Z,K,4.4,mmol/L,ANALYZER-7,METHOD-K-01,RULE-K-V3,ROUTINE\n" for i in range(total)
    )
    client.post(
        "/api/incidents/INC-K-001/cases/import",
        files={"file": ("cases.csv", io.BytesIO((BIG_CSV_HEADER + rows).encode()), "text/csv")},
    )
    client.post("/api/incidents/INC-K-001/analyze")


def test_case_page_defaults_to_page_size_50(client):
    _seed_paginated_incident(client, total=120)

    response = client.get("/api/incidents/INC-K-001/cases/page")

    assert response.status_code == 200
    body = response.json()
    assert body["page"] == 1
    assert body["page_size"] == 50
    assert len(body["items"]) == 50
    assert body["total_count"] == 120
    assert body["filtered_count"] == 120
    assert body["total_pages"] == 3


def test_case_page_never_returns_more_rows_than_page_size_regardless_of_incident_size(client):
    _seed_paginated_incident(client, total=300)

    response = client.get("/api/incidents/INC-K-001/cases/page", params={"page_size": 25})

    assert response.status_code == 200
    body = response.json()
    assert len(body["items"]) == 25
    assert body["total_count"] == 300


def test_case_page_accepts_25_50_100(client):
    _seed_paginated_incident(client, total=120)

    for size in (25, 50, 100):
        response = client.get("/api/incidents/INC-K-001/cases/page", params={"page_size": size})
        assert response.status_code == 200
        assert response.json()["page_size"] == size


def test_case_page_rejects_an_unsupported_page_size(client):
    _seed_paginated_incident(client, total=10)

    response = client.get("/api/incidents/INC-K-001/cases/page", params={"page_size": 17})

    assert response.status_code == 422


def test_case_page_status_filter_narrows_items_and_filtered_count(client):
    client.post("/api/incidents", json=INCIDENT_PAYLOAD)
    client.post("/api/rules", json=RULE_PAYLOAD_FOR_PAGINATION)
    rows = "".join(
        f"P{i:04d},2026-01-10T10:10:00Z,K,5.3,mmol/L,ANALYZER-7,METHOD-K-01,RULE-K-V3,HIGH\n" for i in range(10)
    )
    rows += "".join(
        f"Q{i:04d},2026-01-10T10:10:00Z,K,4.4,mmol/L,ANALYZER-7,METHOD-K-01,RULE-K-V3,ROUTINE\n" for i in range(40)
    )
    client.post(
        "/api/incidents/INC-K-001/cases/import",
        files={"file": ("cases.csv", io.BytesIO((BIG_CSV_HEADER + rows).encode()), "text/csv")},
    )
    client.post("/api/incidents/INC-K-001/analyze")

    response = client.get("/api/incidents/INC-K-001/cases/page", params={"status": "MATERIAL"})

    assert response.status_code == 200
    body = response.json()
    assert body["total_count"] == 50
    assert body["filtered_count"] == 10
    assert len(body["items"]) == 10
    assert all(item["result"]["status"] == "MATERIAL" for item in body["items"])


def test_case_page_item_carries_both_case_and_result(client):
    _seed_paginated_incident(client, total=1)

    response = client.get("/api/incidents/INC-K-001/cases/page")

    item = response.json()["items"][0]
    assert item["case"]["id"] == "P0000"
    assert item["result"]["status"] == "IMMATERIAL"


def test_case_page_returns_404_when_incident_missing(client):
    response = client.get("/api/incidents/does-not-exist/cases/page")

    assert response.status_code == 404
