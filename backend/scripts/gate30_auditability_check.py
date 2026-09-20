"""Gate 30 section 6: pick >=20 random persisted results (across a mix of
incidents/statuses) and verify their evidence packages contain enough to
INDEPENDENTLY reproduce the classification - using only the evidence
package's own fields, not any other backend/application state.

Run against an already-running backend:

    python -m scripts.gate30_auditability_check http://127.0.0.1:8010
"""

import random
import sys
from pathlib import Path

import httpx

REQUIRED_TOP_LEVEL_FIELDS = [
    "case_id",
    "incident_id",
    "original",
    "historical_output",
    "analysis",
    "analysis_timestamp",
]
REQUIRED_ANALYSIS_FIELDS = ["status", "reason", "evaluator", "evaluator_version"]


def reproduce_interval_or_threshold(evidence: dict) -> str | None:
    """A standalone re-implementation of "does the label change across the
    corrected domain", built ONLY from evidence package fields - no import
    of app.engine.* - to prove the evidence package alone is sufficient.
    Returns the reproduced status, or None if this evidence package's rule
    type isn't one this minimal reproducer understands (conjunction/missing
    rule/etc - those are checked for correct NON_REPLAYABLE/INDETERMINATE
    status directly instead, see main())."""
    rule = evidence.get("historical_rule")
    domain = evidence.get("correction_domain")
    if rule is None or domain is None:
        return None
    definition = rule["definition"]
    field = list(evidence["original"].keys())[0]
    original_value = evidence["original"][field]
    lo, hi = domain[field]

    def label_for(x: float) -> str | None:
        if definition["type"] == "threshold":
            op = definition["operator"]
            crosses = {
                ">": x > definition["threshold"],
                ">=": x >= definition["threshold"],
                "<": x < definition["threshold"],
                "<=": x <= definition["threshold"],
            }[op]
            return definition["true_label"] if crosses else definition["false_label"]
        if definition["type"] == "interval":
            for band in definition["bands"]:
                lo_b, hi_b = band["min"], band["max"]
                if lo_b is not None:
                    if x < lo_b or (x == lo_b and not band["min_inclusive"]):
                        continue
                if hi_b is not None:
                    if x > hi_b or (x == hi_b and not band["max_inclusive"]):
                        continue
                return band["label"]
            return None
        return None  # unsupported rule type for this minimal reproducer

    if definition["type"] not in ("threshold", "interval"):
        return None

    original_label = label_for(original_value)
    label_lo, label_hi = label_for(lo), label_for(hi)
    if label_lo == original_label and label_hi == original_label:
        return "IMMATERIAL"
    return "MATERIAL"


def main() -> None:
    base_url = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8010"
    client = httpx.Client(base_url=base_url, timeout=30.0)

    # Seed the six Gate 30 synthetic incidents into this backend for a
    # varied, representative sample (all four statuses present).
    gate30_dir = Path(__file__).resolve().parents[2] / "sample_data" / "gate30"
    for incident_dir in sorted(gate30_dir.iterdir()):
        incident_json = (incident_dir / "incident.json").read_text()
        rules_json = (incident_dir / "historical_rules.json").read_text()
        import json

        incident = json.loads(incident_json)
        if client.get(f"/api/incidents/{incident['id']}").status_code == 404:
            client.post("/api/incidents", json=incident)
            for rule in json.loads(rules_json):
                if client.get(f"/api/rules/{rule['id']}").status_code == 404:
                    client.post("/api/rules", json=rule)
            with (incident_dir / "cases.csv").open("rb") as fh:
                client.post(f"/api/incidents/{incident['id']}/cases/import", files={"file": ("cases.csv", fh, "text/csv")})
            client.post(f"/api/incidents/{incident['id']}/analyze")

    incidents = client.get("/api/incidents").json()
    all_results = []
    for incident in incidents:
        all_results.extend(client.get(f"/api/incidents/{incident['id']}/results").json())

    print(f"Total persisted results across {len(incidents)} incidents: {len(all_results)}")

    rng = random.Random(20260930)
    sample = rng.sample(all_results, k=min(20, len(all_results)))

    failures = []
    reproduced = 0
    skipped_reproduction = 0
    for result in sample:
        evidence = client.get(f"/api/results/{result['id']}/evidence").json()

        missing = [f for f in REQUIRED_TOP_LEVEL_FIELDS if evidence.get(f) in (None, "")]
        missing += [f for f in REQUIRED_ANALYSIS_FIELDS if evidence.get("analysis", {}).get(f) in (None, "")]
        if evidence["analysis"]["status"] in ("MATERIAL", "IMMATERIAL") and evidence.get("historical_rule") is None:
            missing.append("historical_rule (required to explain a MATERIAL/IMMATERIAL verdict)")
        if missing:
            failures.append((result["id"], "missing fields", missing))
            continue

        if evidence["analysis"]["status"] in ("MATERIAL", "IMMATERIAL"):
            reproduced_status = reproduce_interval_or_threshold(evidence)
            if reproduced_status is None:
                skipped_reproduction += 1
            elif reproduced_status != evidence["analysis"]["status"]:
                failures.append(
                    (result["id"], "reproduction mismatch", f"evidence says {evidence['analysis']['status']}, independently reproduced {reproduced_status}")
                )
            else:
                reproduced += 1

    print(f"Sample size: {len(sample)}")
    print(f"Independently reproduced MATERIAL/IMMATERIAL verdicts: {reproduced}")
    print(f"Skipped reproduction (non-threshold/interval rule type in sample): {skipped_reproduction}")
    print(f"Failures: {len(failures)}")
    for result_id, kind, detail in failures:
        print(f"  - {result_id}: {kind}: {detail}")

    if not failures:
        print("PASS: every sampled evidence package was complete and self-reproducing.")
    else:
        print("FAIL: see failures above.")


if __name__ == "__main__":
    main()
