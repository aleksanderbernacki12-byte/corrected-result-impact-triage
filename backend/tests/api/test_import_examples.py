"""docs/DEMO_WALKTHROUGH.md step 12 quotes exact outcomes for the files in
sample_data/import_examples/; these tests keep that text true."""

import io
import json
from collections import Counter
from pathlib import Path

SAMPLE_DATA = Path(__file__).resolve().parents[3] / "sample_data"
DEMO = SAMPLE_DATA / "potassium_calibration_demo"
EXAMPLES = SAMPLE_DATA / "import_examples"
INCIDENT_ID = "POTASSIUM-CALIBRATION-DEMO"


def _seed_demo_incident_without_cases(client):
    client.post("/api/incidents", json=json.loads((DEMO / "incident.json").read_text()))
    for rule in json.loads((DEMO / "historical_rules.json").read_text()):
        client.post("/api/rules", json=rule)


def _upload(client, filename: str):
    return client.post(
        f"/api/incidents/{INCIDENT_ID}/cases/import",
        params={"timezone": "Europe/Stockholm"},
        files={"file": (filename, io.BytesIO((EXAMPLES / filename).read_bytes()), "text/csv")},
    )


def test_the_file_with_errors_is_rejected_on_exactly_the_documented_lines(client):
    _seed_demo_incident_without_cases(client)

    response = _upload(client, "potassium_demo_upload_with_errors.csv")

    assert response.status_code == 422
    errors = response.json()["detail"]["errors"]
    assert [error.split(":")[0] for error in errors] == ["Line 7", "Line 8", "Line 10"]
    assert "original_value '3,0 H' is not a plain decimal number" in errors[0]
    assert "analyte 'Na'" in errors[1]
    assert "outside the incident's affected period" in errors[2]


def test_the_corrected_file_imports_and_analyzes_to_the_documented_mix(client):
    _seed_demo_incident_without_cases(client)

    response = _upload(client, "potassium_demo_upload.csv")
    results = client.post(f"/api/incidents/{INCIDENT_ID}/analyze").json()

    assert response.status_code == 201
    assert len(response.json()) == 10
    assert Counter(result["status"] for result in results) == {"MATERIAL": 4, "IMMATERIAL": 5, "NON_REPLAYABLE": 1}
