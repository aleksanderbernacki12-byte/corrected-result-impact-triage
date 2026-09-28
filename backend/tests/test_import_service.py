from datetime import datetime, timezone

import pytest

from app.domain.corrections import RelativeIntervalCorrection
from app.domain.models import HistoricalCase, Incident
from app.services.import_service import CaseImportError, parse_cases_csv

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


@pytest.mark.parametrize(
    ("raw", "censoring", "value"),
    [
        ("<2.0", "<", 2.0),
        ("<=2.0", "<=", 2.0),
        ("≤2.0", "<=", 2.0),
        (">100", ">", 100.0),
        (">=100", ">=", 100.0),
        ("≥100", ">=", 100.0),
        ("< 2.0", "<", 2.0),
    ],
)
def test_censored_values_are_imported_with_their_sign(raw, censoring, value):
    cases = parse_cases_csv(_csv(f"P001,2026-01-10T10:10:00Z,K,{raw},mmol/L,ANALYZER-7,M1,RULE-K-V3,LOW"), incident=_incident())

    assert (cases[0].censoring, cases[0].original_value) == (censoring, value)


def test_a_censored_value_may_use_a_decimal_comma_in_a_semicolon_file():
    data = (
        "case_id;timestamp;analyte;original_value;unit;instrument_id;historical_output\n"
        "P001;2026-01-10T10:10:00Z;K;<3,0;mmol/L;ANALYZER-7;LOW\n"
    ).encode()

    cases = parse_cases_csv(data, incident=_incident())

    assert (cases[0].censoring, cases[0].original_value) == ("<", 3.0)


def test_uncensored_values_have_no_censoring():
    cases = parse_cases_csv(_csv("P001,2026-01-10T10:10:00Z,K,4.4,mmol/L,ANALYZER-7,M1,RULE-K-V3,ROUTINE"), incident=_incident())

    assert cases[0].censoring is None


@pytest.mark.parametrize("raw", ["<", "<abc", "<<2", "<=>2", ">nan", "<1e", "<\t2"])
def test_a_sign_without_a_plain_number_is_rejected(raw):
    with pytest.raises(CaseImportError) as error:
        parse_cases_csv(_csv(f"P001,2026-01-10T10:10:00Z,K,{raw},mmol/L,ANALYZER-7,M1,RULE-K-V3,LOW"), incident=_incident())

    assert f"original_value '{raw}' is not a plain decimal number" in error.value.errors[0]


@pytest.mark.parametrize("raw", ["1e999", "<1e999", "-1e999"])
def test_a_value_too_large_for_a_finite_number_is_rejected(raw):
    with pytest.raises(CaseImportError) as error:
        parse_cases_csv(_csv(f"P001,2026-01-10T10:10:00Z,K,{raw},mmol/L,ANALYZER-7,M1,RULE-K-V3,LOW"), incident=_incident())

    assert f"original_value '{raw}' is too large to be a finite number" in error.value.errors[0]
