from typing import IO

import pandas as pd

from app.domain.models import HistoricalCase

REQUIRED_COLUMNS = [
    "case_id",
    "timestamp",
    "analyte",
    "original_value",
    "unit",
    "instrument_id",
    "historical_output",
]


def parse_cases_csv(source: str | IO[str], incident_id: str) -> list[HistoricalCase]:
    """Parse the CSV format from PROJECT_CONTEXT.md section 18 into
    HistoricalCase models scoped to the given incident.

    The documented column set has no `patient_ref` column, so when one isn't
    present each case's patient_ref falls back to its case_id.
    """
    frame = pd.read_csv(source, dtype=str)

    missing = [column for column in REQUIRED_COLUMNS if column not in frame.columns]
    if missing:
        raise ValueError(f"CSV is missing required columns: {', '.join(missing)}")

    def clean(value: object) -> str | None:
        return None if value is None or pd.isna(value) else str(value)

    cases = []
    for row in frame.to_dict(orient="records"):
        patient_ref = clean(row.get("patient_ref")) or row["case_id"]
        cases.append(
            HistoricalCase(
                id=row["case_id"],
                incident_id=incident_id,
                patient_ref=patient_ref,
                timestamp=row["timestamp"],
                analyte=row["analyte"],
                original_value=float(row["original_value"]),
                unit=row["unit"],
                instrument_id=row["instrument_id"],
                method_id=clean(row.get("method_id")),
                historical_rule_id=clean(row.get("historical_rule_id")),
                historical_output=row["historical_output"],
            )
        )
    return cases
