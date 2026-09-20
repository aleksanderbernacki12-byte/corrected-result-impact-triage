INCIDENT_PAYLOAD = {
    "id": "INC-K-001",
    "name": "Potassium calibration bias",
    "analyte": "K",
    "instrument_id": "ANALYZER-7",
    "affected_start": "2026-01-10T00:00:00Z",
    "affected_end": "2026-01-12T00:00:00Z",
    "correction": {"type": "relative_interval", "subtract_min": 0.2, "subtract_max": 0.5},
}


def test_create_incident_returns_201_with_the_created_incident(client):
    response = client.post("/api/incidents", json=INCIDENT_PAYLOAD)

    assert response.status_code == 201
    body = response.json()
    assert body["id"] == "INC-K-001"
    assert body["correction"]["type"] == "relative_interval"


def test_get_incident_returns_the_created_incident(client):
    client.post("/api/incidents", json=INCIDENT_PAYLOAD)

    response = client.get("/api/incidents/INC-K-001")

    assert response.status_code == 200
    assert response.json()["name"] == "Potassium calibration bias"


def test_get_incident_returns_404_when_missing(client):
    response = client.get("/api/incidents/does-not-exist")

    assert response.status_code == 404


def test_list_incidents_returns_all_created_incidents(client):
    client.post("/api/incidents", json=INCIDENT_PAYLOAD)
    client.post("/api/incidents", json={**INCIDENT_PAYLOAD, "id": "INC-K-002"})

    response = client.get("/api/incidents")

    assert response.status_code == 200
    ids = {incident["id"] for incident in response.json()}
    assert ids == {"INC-K-001", "INC-K-002"}
