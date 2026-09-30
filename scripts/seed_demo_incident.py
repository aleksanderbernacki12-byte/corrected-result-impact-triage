"""Seeds a running backend with a synthetic demo incident via HTTP, so
`docker compose up` plus one command satisfies PROJECT_CONTEXT.md section 24
steps 4-5 (import the demo incident, analyze 500+ cases) without hand-typed
curl commands.

    python3 scripts/seed_demo_incident.py [base_url] [dataset_dir]

base_url defaults to http://127.0.0.1:8000. dataset_dir is a directory name
under sample_data/ (default: "" - the original Phase 4 potassium_incident
dataset at the sample_data/ root); pass "potassium_calibration_demo" for
the Gate 31 canonical demo dataset instead.

The API needs a signed-in admin. Set TRIAGE_API_TOKEN to the output of
`python -m app.cli issue-token --email <admin email>` (see README).
"""

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

SAMPLE_DATA_DIR = Path(__file__).resolve().parents[1] / "sample_data"
TOKEN = os.environ.get("TRIAGE_API_TOKEN", "")


def post_json(base_url: str, path: str, payload: dict) -> None:
    body = json.dumps(payload).encode()
    request = urllib.request.Request(
        f"{base_url}{path}", data=body, headers={"Content-Type": "application/json", "Authorization": f"Bearer {TOKEN}"}, method="POST"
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
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}", "Authorization": f"Bearer {TOKEN}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request) as response:
            response.read()
    except urllib.error.HTTPError as error:
        # The importer lists every rejected row in the body; urllib's own
        # message would only say "HTTP Error 422".
        errors = json.loads(error.read()).get("detail", {}).get("errors", [])
        sys.exit(f"Import rejected ({error.code}):\n" + "\n".join(f"  {message}" for message in errors))


def main() -> None:
    if not TOKEN:
        sys.exit("Set TRIAGE_API_TOKEN to a token from `python -m app.cli issue-token --email <admin email>` (see README).")
    base_url = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
    dataset_dir = SAMPLE_DATA_DIR / sys.argv[2] if len(sys.argv) > 2 else SAMPLE_DATA_DIR

    incident = json.loads((dataset_dir / "incident.json").read_text())
    incident_id = incident["id"]
    print(f"Creating incident {incident_id}...")
    post_json(base_url, "/api/incidents", incident)

    rules = json.loads((dataset_dir / "historical_rules.json").read_text())
    for rule in rules:
        print(f"Creating rule {rule['id']}...")
        post_json(base_url, "/api/rules", rule)

    print("Importing cases...")
    csv_path = next(dataset_dir.glob("*.csv"))
    post_csv(base_url, f"/api/incidents/{incident_id}/cases/import", csv_path)

    print("Running analysis...")
    post_json(base_url, f"/api/incidents/{incident_id}/analyze", {})

    print(f"Done. Reload the app and open /incidents/{incident_id} (https://localhost under Docker Compose).")


if __name__ == "__main__":
    main()
