import io

from tests.api.test_incidents_api import INCIDENT_PAYLOAD
from tests.api.test_rules_api import RULE_PAYLOAD

DEMO_CSV = (
    "case_id,timestamp,analyte,original_value,unit,instrument_id,method_id,historical_rule_id,historical_output\n"
    "A,2026-01-10T10:10:00Z,K,4.4,mmol/L,ANALYZER-7,METHOD-K-01,RULE-K-V3,ROUTINE\n"
    "B,2026-01-10T10:11:00Z,K,5.2,mmol/L,ANALYZER-7,METHOD-K-01,RULE-K-V3,HIGH\n"
    "C,2026-01-10T10:12:00Z,K,6.4,mmol/L,ANALYZER-7,METHOD-K-01,RULE-K-V3,CRITICAL\n"
    "D,2026-01-10T10:13:00Z,K,3.6,mmol/L,ANALYZER-7,METHOD-K-01,,ROUTINE\n"
)


def _seed_demo_incident(client):
    client.post("/api/incidents", json=INCIDENT_PAYLOAD)
    client.post("/api/rules", json=RULE_PAYLOAD)
    client.post(
        "/api/incidents/INC-K-001/cases/import",
        files={"file": ("cases.csv", io.BytesIO(DEMO_CSV.encode()), "text/csv")},
    )


def test_analyze_incident_returns_a_result_per_case(client):
    _seed_demo_incident(client)

    response = client.post("/api/incidents/INC-K-001/analyze")

    assert response.status_code == 200
    results = response.json()
    assert len(results) == 4
    by_case = {r["case_id"]: r for r in results}
    assert by_case["A"]["status"] == "IMMATERIAL"
    assert by_case["B"]["status"] == "MATERIAL"
    assert by_case["C"]["status"] == "MATERIAL"
    assert by_case["C"]["witness"] == {"potassium": 5.9}
    assert by_case["D"]["status"] == "NON_REPLAYABLE"


def test_analyze_incident_returns_404_when_incident_missing(client):
    response = client.post("/api/incidents/does-not-exist/analyze")

    assert response.status_code == 404


def test_get_results_can_be_filtered_by_status(client):
    _seed_demo_incident(client)
    client.post("/api/incidents/INC-K-001/analyze")

    response = client.get("/api/incidents/INC-K-001/results", params={"status": "MATERIAL"})

    assert response.status_code == 200
    results = response.json()
    assert len(results) == 2
    assert all(r["status"] == "MATERIAL" for r in results)


def test_get_case_result_returns_the_latest_analysis_for_that_case(client):
    _seed_demo_incident(client)
    client.post("/api/incidents/INC-K-001/analyze")

    response = client.get("/api/incidents/INC-K-001/cases/A/result")

    assert response.status_code == 200
    assert response.json()["case_id"] == "A"
    assert response.json()["status"] == "IMMATERIAL"


def test_get_case_result_returns_404_when_never_analyzed(client):
    _seed_demo_incident(client)

    response = client.get("/api/incidents/INC-K-001/cases/A/result")

    assert response.status_code == 404


def test_get_case_results_returns_full_audit_history_newest_first(client):
    _seed_demo_incident(client)
    client.post("/api/incidents/INC-K-001/analyze")
    client.post("/api/incidents/INC-K-001/analyze")  # rerun creates a second version

    response = client.get("/api/incidents/INC-K-001/cases/A/results")

    assert response.status_code == 200
    results = response.json()
    assert len(results) == 2
    assert results[0]["created_at"] >= results[1]["created_at"]
    assert all(r["case_id"] == "A" for r in results)


def test_get_case_results_returns_empty_list_when_never_analyzed(client):
    _seed_demo_incident(client)

    response = client.get("/api/incidents/INC-K-001/cases/A/results")

    assert response.status_code == 200
    assert response.json() == []


def test_get_evidence_for_a_result_includes_full_explanation(client):
    _seed_demo_incident(client)
    client.post("/api/incidents/INC-K-001/analyze")
    case_result = client.get("/api/incidents/INC-K-001/cases/C/result").json()

    response = client.get(f"/api/results/{case_result['id']}/evidence")

    assert response.status_code == 200
    evidence = response.json()
    assert evidence["case_id"] == "C"
    assert evidence["original"] == {"potassium": 6.4}
    assert evidence["historical_output"] == "CRITICAL"
    assert evidence["analysis"]["status"] == "MATERIAL"


def test_get_evidence_returns_404_when_result_missing(client):
    response = client.get("/api/results/does-not-exist/evidence")

    assert response.status_code == 404


def test_export_incident_results_returns_csv(client):
    _seed_demo_incident(client)
    client.post("/api/incidents/INC-K-001/analyze")

    response = client.get("/api/incidents/INC-K-001/results/export")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment" in response.headers["content-disposition"]
    lines = response.text.strip().splitlines()
    assert len(lines) == 5  # header + 4 demo cases
    assert lines[0].split(",")[0] == "id"


def test_export_incident_results_respects_status_filter(client):
    _seed_demo_incident(client)
    client.post("/api/incidents/INC-K-001/analyze")

    response = client.get("/api/incidents/INC-K-001/results/export", params={"status": "MATERIAL"})

    assert response.status_code == 200
    lines = response.text.strip().splitlines()
    assert len(lines) == 3  # header + 2 MATERIAL cases (B, C)


def test_export_incident_results_returns_404_when_incident_missing(client):
    response = client.get("/api/incidents/does-not-exist/results/export")

    assert response.status_code == 404


def test_export_after_reanalysis_has_one_row_per_case(client):
    _seed_demo_incident(client)
    client.post("/api/incidents/INC-K-001/analyze")
    client.post("/api/incidents/INC-K-001/analyze")

    response = client.get("/api/incidents/INC-K-001/results/export")

    case_ids = [row.split(",")[2] for row in response.text.strip().splitlines()[1:]]
    assert case_ids == ["A", "B", "C", "D"]


def test_filtered_export_uses_each_cases_latest_status_not_its_history(client):
    # First run without the rule on file: A-C are NON_REPLAYABLE. Once the
    # rule is registered and the incident re-analyzed, only D (no rule id)
    # still is - the superseded NON_REPLAYABLE results must not leak back in.
    client.post("/api/incidents", json=INCIDENT_PAYLOAD)
    client.post(
        "/api/incidents/INC-K-001/cases/import",
        files={"file": ("cases.csv", io.BytesIO(DEMO_CSV.encode()), "text/csv")},
    )
    client.post("/api/incidents/INC-K-001/analyze")
    client.post("/api/rules", json=RULE_PAYLOAD)
    client.post("/api/incidents/INC-K-001/analyze")

    response = client.get("/api/incidents/INC-K-001/results/export", params={"status": "NON_REPLAYABLE"})

    case_ids = [row.split(",")[2] for row in response.text.strip().splitlines()[1:]]
    assert case_ids == ["D"]


def test_two_incidents_can_share_a_case_id_without_mixing_cases_or_results(client):
    _seed_demo_incident(client)
    client.post("/api/incidents", json={**INCIDENT_PAYLOAD, "id": "INC-K-002"})
    other_csv = DEMO_CSV.replace("K,4.4,", "K,7.9,").replace("ROUTINE\n", "CRITICAL\n", 1)
    import_response = client.post(
        "/api/incidents/INC-K-002/cases/import",
        files={"file": ("cases.csv", io.BytesIO(other_csv.encode()), "text/csv")},
    )
    assert import_response.status_code == 201

    client.post("/api/incidents/INC-K-001/analyze")
    client.post("/api/incidents/INC-K-002/analyze")

    first_case = client.get("/api/incidents/INC-K-001/cases/A").json()
    second_case = client.get("/api/incidents/INC-K-002/cases/A").json()
    assert (first_case["incident_id"], first_case["original_value"]) == ("INC-K-001", 4.4)
    assert (second_case["incident_id"], second_case["original_value"]) == ("INC-K-002", 7.9)

    first_history = client.get("/api/incidents/INC-K-001/cases/A/results").json()
    assert [r["incident_id"] for r in first_history] == ["INC-K-001"]

    second_result = client.get("/api/incidents/INC-K-002/cases/A/result").json()
    evidence = client.get(f"/api/results/{second_result['id']}/evidence").json()
    assert evidence["original"] == {"potassium": 7.9}


def test_case_routes_return_404_for_a_case_in_another_incident(client):
    _seed_demo_incident(client)
    client.post("/api/incidents", json={**INCIDENT_PAYLOAD, "id": "INC-K-002"})

    assert client.get("/api/incidents/INC-K-002/cases/A").status_code == 404
    assert client.post("/api/incidents/INC-K-002/cases/A/analyze").status_code == 404
