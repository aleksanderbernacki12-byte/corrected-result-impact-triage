from datetime import datetime, timezone

from app.domain.corrections import RelativeIntervalCorrection
from app.domain.models import HistoricalCase, Incident
from app.services.import_service import parse_cases_csv

CSV_HEADER = "case_id,timestamp,analyte,original_value,unit,instrument_id,method_id,historical_rule_id,historical_output\n"


def _csv(*rows: str) -> bytes:
    return (CSV_HEADER + "\n".join(rows) + "\n").encode()


def _incident() -> Incident:
    return Incident(
        id="INC-K-001",
        name="Potassium calibration bias",
        analyte="K",
        instrument_id="ANALYZER-7",
        affected_start=datetime(2026, 1, 10, tzinfo=timezone.utc),
        affected_end=datetime(2026, 1, 12, tzinfo=timezone.utc),
        correction=RelativeIntervalCorrection(subtract_min=0.2, subtract_max=0.5),
    )


def test_parse_cases_csv_parses_every_row_into_a_historical_case():
    csv_content = _csv(
        "P001,2026-01-10T10:10:00Z,K,4.4,mmol/L,ANALYZER-7,METHOD-K-01,RULE-K-V3,ROUTINE",
        "P002,2026-01-10T10:12:00Z,K,5.2,mmol/L,ANALYZER-7,METHOD-K-01,RULE-K-V3,HIGH",
    )

    cases = parse_cases_csv(csv_content, incident=_incident())

    assert len(cases) == 2
    assert all(isinstance(case, HistoricalCase) for case in cases)
    assert cases[0].id == "P001"
    assert cases[0].original_value == 4.4
    assert cases[0].historical_rule_id == "RULE-K-V3"


def test_parse_cases_csv_assigns_the_given_incident_id_to_every_case():
    csv_content = _csv("P001,2026-01-10T10:10:00Z,K,4.4,mmol/L,ANALYZER-7,METHOD-K-01,RULE-K-V3,ROUTINE")

    cases = parse_cases_csv(csv_content, incident=_incident())

    assert cases[0].incident_id == "INC-K-001"


def test_parse_cases_csv_treats_empty_historical_rule_id_as_missing():
    # P004 has no historical_rule_id -> the trailing comma leaves it empty.
    csv_content = _csv("P004,2026-01-10T10:15:00Z,K,3.6,mmol/L,ANALYZER-7,METHOD-K-01,,ROUTINE")

    cases = parse_cases_csv(csv_content, incident=_incident())

    assert cases[0].historical_rule_id is None


def test_parse_cases_csv_defaults_patient_ref_to_case_id_when_column_is_absent():
    csv_content = _csv("P001,2026-01-10T10:10:00Z,K,4.4,mmol/L,ANALYZER-7,METHOD-K-01,RULE-K-V3,ROUTINE")

    cases = parse_cases_csv(csv_content, incident=_incident())

    assert cases[0].patient_ref == "P001"


def test_parse_cases_csv_uses_an_explicit_patient_ref_column_when_present():
    csv_content = (
        "case_id,patient_ref,timestamp,analyte,original_value,unit,instrument_id,method_id,historical_rule_id,historical_output\n"
        "P001,SYN-A1,2026-01-10T10:10:00Z,K,4.4,mmol/L,ANALYZER-7,METHOD-K-01,RULE-K-V3,ROUTINE\n"
    ).encode()

    cases = parse_cases_csv(csv_content, incident=_incident())

    assert cases[0].patient_ref == "SYN-A1"
