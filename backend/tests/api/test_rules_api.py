RULE_PAYLOAD = {
    "id": "RULE-K-V3",
    "version": "3",
    "valid_from": "2025-01-01T00:00:00Z",
    "unit": "mmol/L",
    "definition": {
        "type": "interval",
        "field": "potassium",
        "bands": [
            {"label": "LOW", "max": 3.5, "max_inclusive": False},
            {"label": "ROUTINE", "min": 3.5, "min_inclusive": True, "max": 5.0, "max_inclusive": True},
            {"label": "HIGH", "min": 5.0, "min_inclusive": False, "max": 6.0, "max_inclusive": False},
            {"label": "CRITICAL", "min": 6.0, "min_inclusive": True},
        ],
    },
}


def test_create_rule_returns_201_with_the_created_rule(client):
    response = client.post("/api/rules", json=RULE_PAYLOAD)

    assert response.status_code == 201
    assert response.json()["id"] == "RULE-K-V3"


def test_get_rule_returns_404_when_missing(client):
    response = client.get("/api/rules/does-not-exist")

    assert response.status_code == 404


def test_list_rules_returns_all_created_rules(client):
    client.post("/api/rules", json=RULE_PAYLOAD)

    response = client.get("/api/rules")

    assert response.status_code == 200
    assert response.json()[0]["id"] == "RULE-K-V3"
