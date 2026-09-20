"""Seeds a running backend with the Phase 4 synthetic potassium incident
(sample_data/) via HTTP, so `docker compose up` plus one command satisfies
PROJECT_CONTEXT.md section 24 steps 4-5 (import the demo incident, analyze
500+ cases) without hand-typed curl commands.

    python3 scripts/seed_demo_incident.py [base_url]

base_url defaults to http://127.0.0.1:8000.
"""

import json
import sys
import urllib.request
from pathlib import Path

SAMPLE_DATA_DIR = Path(__file__).resolve().parents[1] / "sample_data"


def post_json(base_url: str, path: str, payload: dict) -> None:
    body = json.dumps(payload).encode()
    request = urllib.request.Request(
        f"{base_url}{path}", data=body, headers={"Content-Type": "application/json"}, method="POST"
    )
    with urllib.request.urlopen(request) as response:
        response.read()


def post_csv(base_url: str, path: str, csv_path: Path) -> None:
    boundary = "----seed-demo-incident"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{csv_path.name}"\r\n'
        "Content-Type: text/csv\r\n\r\n"
    ).encode() + csv_path.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    request = urllib.request.Request(
        f"{base_url}{path}",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(request) as response:
        response.read()


def main() -> None:
    base_url = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"

    incident = json.loads((SAMPLE_DATA_DIR / "incident.json").read_text())
    incident_id = incident["id"]
    print(f"Creating incident {incident_id}...")
    post_json(base_url, "/api/incidents", incident)

    rules = json.loads((SAMPLE_DATA_DIR / "historical_rules.json").read_text())
    for rule in rules:
        print(f"Creating rule {rule['id']}...")
        post_json(base_url, "/api/rules", rule)

    print("Importing cases...")
    post_csv(base_url, f"/api/incidents/{incident_id}/cases/import", SAMPLE_DATA_DIR / "potassium_incident.csv")

    print("Running analysis...")
    post_json(base_url, f"/api/incidents/{incident_id}/analyze", {})

    print(f"Done. Open http://127.0.0.1:3000/incidents/{incident_id}")


if __name__ == "__main__":
    main()
