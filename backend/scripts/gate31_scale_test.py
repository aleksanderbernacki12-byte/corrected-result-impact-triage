"""Gate 31 section 2: re-run the Gate 30 scale test (500 / 5,000 / 50,000
cases) and additionally measure the paginated Case List's first-page
response time and size, to confirm the Gate 30 section 1.6 bottleneck
(unpaginated Case List: ~12s/19MB at 5,000 cases, did not complete at
50,000) is actually fixed. Run directly:

    python -m scripts.gate31_scale_test
"""

import io
import os
import time
from pathlib import Path

DB_PATH = Path(__file__).resolve().parents[1] / "gate31_scale_test.db"
DB_PATH.unlink(missing_ok=True)
os.environ["DATABASE_URL"] = f"sqlite:///{DB_PATH}"

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.auth.roles import Role  # noqa: E402
from app.db.migrate import migrate  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from scripts.auth_helper import create_signed_in_user  # noqa: E402
from scripts.gate30_scale_test import cases_to_csv  # noqa: E402
from scripts.generate_potassium_incident import (  # noqa: E402
    build_incident,
    build_potassium_rule,
    build_review_rule,
    generate_cases,
)

SCALES = [500, 5_000, 50_000]


def run_scale(client: TestClient, scale: int) -> dict:
    incident_id = f"INC-SCALE31-{scale}"
    incident = build_incident()
    incident.id = incident_id
    client.post("/api/incidents", json=incident.model_dump(mode="json"))

    potassium_rule = build_potassium_rule()
    review_rule = build_review_rule()
    cases = generate_cases(incident, potassium_rule, review_rule, total=scale, seed=scale)
    for case in cases:
        case.id = f"S{scale}-{case.id}"
        case.patient_ref = case.id
    csv_bytes = cases_to_csv(cases)

    t0 = time.perf_counter()
    import_response = client.post(
        f"/api/incidents/{incident_id}/cases/import",
        files={"file": ("cases.csv", io.BytesIO(csv_bytes), "text/csv")},
    )
    import_seconds = time.perf_counter() - t0
    assert import_response.status_code == 201, import_response.text

    t0 = time.perf_counter()
    analyze_response = client.post(f"/api/incidents/{incident_id}/analyze")
    analyze_seconds = time.perf_counter() - t0
    assert analyze_response.status_code == 200, analyze_response.text
    assert len(analyze_response.json()) == scale

    t0 = time.perf_counter()
    read_response = client.get(f"/api/incidents/{incident_id}/results")
    read_seconds = time.perf_counter() - t0
    assert len(read_response.json()) == scale

    # The thing Gate 30 found broken: loading the Case List. Now measured as
    # ONE page (default page_size=50), which must stay small and fast
    # regardless of how many cases the incident actually has.
    t0 = time.perf_counter()
    page_response = client.get(f"/api/incidents/{incident_id}/cases/page")
    page_seconds = time.perf_counter() - t0
    page_body = page_response.json()
    assert page_response.status_code == 200
    assert len(page_body["items"]) == min(50, scale)
    assert page_body["total_count"] == scale

    # Also confirm the LAST page (worst case: has to walk the full filtered
    # list to find the tail) stays fast.
    last_page_number = page_body["total_pages"]
    t0 = time.perf_counter()
    last_page_response = client.get(f"/api/incidents/{incident_id}/cases/page", params={"page": last_page_number})
    last_page_seconds = time.perf_counter() - t0
    assert last_page_response.status_code == 200

    return {
        "scale": scale,
        "import_seconds": import_seconds,
        "analyze_seconds": analyze_seconds,
        "analyze_cases_per_sec": scale / analyze_seconds,
        "read_all_results_seconds": read_seconds,
        "case_list_first_page_seconds": page_seconds,
        "case_list_first_page_bytes": len(page_response.content),
        "case_list_last_page_seconds": last_page_seconds,
        "db_file_bytes": DB_PATH.stat().st_size,
    }


def main() -> None:
    # The API no longer creates tables on startup, and every route needs a signed-in user.
    migrate(f"sqlite:///{DB_PATH}")
    with SessionLocal() as db:
        token = create_signed_in_user(db, "scale-test@example.invalid", Role.ADMIN)
        db.commit()
    with TestClient(app) as client:
        client.headers["Authorization"] = f"Bearer {token}"
        potassium_rule = build_potassium_rule()
        review_rule = build_review_rule()
        client.post("/api/rules", json=potassium_rule.model_dump(mode="json"))
        client.post("/api/rules", json=review_rule.model_dump(mode="json"))

        header = (
            f"{'scale':>8} {'import_s':>10} {'analyze_s':>10} {'cases/sec':>10} "
            f"{'read_s':>8} {'page1_s':>8} {'page1_KB':>9} {'lastpage_s':>11} {'db_MB':>8}"
        )
        print(header)
        for scale in SCALES:
            stats = run_scale(client, scale)
            print(
                f"{stats['scale']:>8} "
                f"{stats['import_seconds']:>10.3f} "
                f"{stats['analyze_seconds']:>10.3f} "
                f"{stats['analyze_cases_per_sec']:>10.1f} "
                f"{stats['read_all_results_seconds']:>8.3f} "
                f"{stats['case_list_first_page_seconds']:>8.3f} "
                f"{stats['case_list_first_page_bytes'] / 1000:>9.1f} "
                f"{stats['case_list_last_page_seconds']:>11.3f} "
                f"{stats['db_file_bytes'] / 1_000_000:>8.2f}"
            )

    DB_PATH.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
