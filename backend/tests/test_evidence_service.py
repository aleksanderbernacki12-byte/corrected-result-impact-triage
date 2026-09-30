import csv
import io
from datetime import datetime, timezone

from app.domain.corrections import CategoricalCorrection, IntervalCorrection, RelativeIntervalCorrection
from app.domain.enums import MaterialityStatus
from app.domain.models import HistoricalCase, HistoricalRule, Incident
from app.domain.rules import ConjunctionCondition, ConjunctionRule, IntervalBand, IntervalRule
from app.domain.models import AnalysisResult
from app.services.evidence_service import build_evidence_package, export_results_csv


def _incident(correction=None) -> Incident:
    return Incident(
        id="INC-K-001",
        name="Potassium calibration bias",
        analyte="K",
        instrument_id="ANALYZER-7",
        affected_start=datetime(2026, 1, 10, tzinfo=timezone.utc),
        affected_end=datetime(2026, 1, 12, tzinfo=timezone.utc),
        correction=correction or IntervalCorrection(low=4.7, high=5.0),
    )


def _case() -> HistoricalCase:
    return HistoricalCase(
        id="P002",
        incident_id="INC-K-001",
        patient_ref="SYN-002",
        timestamp=datetime(2026, 1, 10, 10, 12, tzinfo=timezone.utc),
        analyte="K",
        original_value=5.2,
        unit="mmol/L",
        instrument_id="ANALYZER-7",
        historical_rule_id="RULE-K-V3",
        historical_output="HIGH",
    )


def _rule() -> HistoricalRule:
    return HistoricalRule(
        id="RULE-K-V3",
        version="3",
        valid_from=datetime(2025, 1, 1, tzinfo=timezone.utc),
        definition=IntervalRule(
            field="potassium",
            bands=[
                IntervalBand(label="LOW", max=3.5, max_inclusive=False),
                IntervalBand(label="ROUTINE", min=3.5, min_inclusive=True, max=5.0, max_inclusive=True),
                IntervalBand(label="HIGH", min=5.0, min_inclusive=False, max=6.0, max_inclusive=False),
                IntervalBand(label="CRITICAL", min=6.0, min_inclusive=True),
            ],
        ),
    )


def _result(**overrides) -> AnalysisResult:
    """build_evidence_package() is only ever called (api/analysis.py) with a
    persisted AnalysisResult, never a bare MaterialityResult - it needs
    created_at for the evidence package's auditability requirements (Gate 30
    section 6: reproduce a result without hidden application state)."""
    fields = dict(
        id="AN-1",
        incident_id="INC-K-001",
        case_id="P002",
        historical_rule_id="RULE-K-V3",
        correction_hash="abc123",
        created_at=datetime(2026, 1, 10, 10, 15, tzinfo=timezone.utc),
        status=MaterialityStatus.MATERIAL,
        reason="Corrected value 4.7 changes classification from 'HIGH' to 'ROUTINE'",
        witness={"potassium": 4.7},
        certificate=None,
        evaluator="interval_v1",
        evaluator_version="1.0.0",
    )
    fields.update(overrides)
    return AnalysisResult(**fields)


def test_evidence_package_carries_original_value_keyed_by_the_rule_field():
    package = build_evidence_package(result=_result(), case=_case(), incident=_incident(), rule=_rule())

    assert package.case_id == "P002"
    assert package.incident_id == "INC-K-001"
    assert package.original == {"potassium": 5.2}


def test_evidence_package_includes_the_resolved_correction_domain():
    package = build_evidence_package(
        result=_result(), case=_case(), incident=_incident(IntervalCorrection(low=4.7, high=5.0)), rule=_rule()
    )

    assert package.correction_domain == {"potassium": [4.7, 5.0]}


def test_evidence_package_includes_the_historical_rule_definition():
    package = build_evidence_package(result=_result(), case=_case(), incident=_incident(), rule=_rule())

    assert package.historical_rule["definition"]["type"] == "interval"
    assert package.historical_output == "HIGH"


def test_evidence_package_includes_the_analysis_outcome():
    package = build_evidence_package(result=_result(), case=_case(), incident=_incident(), rule=_rule())

    assert package.analysis["status"] == "MATERIAL"
    assert package.analysis["witness"] == {"potassium": 4.7}


def test_evidence_package_handles_a_missing_historical_rule():
    result = _result(status=MaterialityStatus.NON_REPLAYABLE, reason="Historical decision rule is unavailable", witness=None)
    package = build_evidence_package(result=result, case=_case(), incident=_incident(), rule=None)

    assert package.historical_rule is None
    # falls back to the incident's analyte as the field key when no rule is available
    assert package.original == {"K": 5.2}


def test_evidence_package_handles_a_correction_without_a_numeric_domain():
    incident = _incident(CategoricalCorrection(admissible_categories={"SE", "NO"}))
    package = build_evidence_package(result=_result(), case=_case(), incident=incident, rule=_rule())

    assert package.correction_domain is None


def test_evidence_package_includes_enough_to_reproduce_the_result_without_hidden_state():
    """Gate 30 section 6: an evidence package must carry the historical rule
    VERSION (not just its definition), the evaluator name/version that
    produced the result, and the analysis timestamp - without these, a
    result can't be independently reproduced later if the rule or evaluator
    changes."""
    package = build_evidence_package(result=_result(), case=_case(), incident=_incident(), rule=_rule())

    assert package.historical_rule["id"] == "RULE-K-V3"
    assert package.historical_rule["version"] == "3"
    assert package.analysis["evaluator"] == "interval_v1"
    assert package.analysis["evaluator_version"] == "1.0.0"
    assert package.analysis_timestamp == datetime(2026, 1, 10, 10, 15, tzinfo=timezone.utc)


def test_evidence_package_handles_a_rule_type_without_a_field_attribute():
    # ConjunctionRule (INDETERMINATE-only, no evaluator) has no single
    # `.field` the way ThresholdRule/IntervalRule do - must fall back to the
    # incident's analyte instead of crashing.
    conjunction_rule = HistoricalRule(
        id="RULE-REVIEW-1",
        version="1",
        valid_from=datetime(2025, 1, 1, tzinfo=timezone.utc),
        definition=ConjunctionRule(
            conditions=[ConjunctionCondition(field="potassium", operator=">", threshold=5.0)],
            true_label="REVIEW",
            false_label="NO_REVIEW",
        ),
    )
    result = _result(status=MaterialityStatus.INDETERMINATE, reason="No evaluator for 'conjunction'", witness=None)

    package = build_evidence_package(result=result, case=_case(), incident=_incident(), rule=conjunction_rule)

    assert package.original == {"K": 5.2}
    assert package.historical_rule["definition"]["type"] == "conjunction"


# --- CSV result export (PROJECT_CONTEXT.md section 23, Phase 6) -----------

def _analysis_result(**overrides) -> AnalysisResult:
    fields = dict(
        id="AN-1",
        incident_id="INC-K-001",
        case_id="P002",
        historical_rule_id="RULE-K-V3",
        correction_hash="abc123",
        created_at=datetime(2026, 1, 10, 10, 12, tzinfo=timezone.utc),
        status=MaterialityStatus.MATERIAL,
        reason="Corrected value 4.7 changes classification from 'HIGH' to 'ROUTINE'",
        witness={"potassium": 4.7},
        certificate=None,
        evaluator="interval_v1",
        evaluator_version="1.0.0",
    )
    fields.update(overrides)
    return AnalysisResult(**fields)


def _export_entry(result: AnalysisResult):
    case = _case().model_copy(update={"id": result.case_id})
    return result, case, build_evidence_package(result=result, case=case, incident=_incident(), rule=_rule())


def test_export_results_csv_has_a_header_row_with_every_field():
    csv_text = export_results_csv([])
    header = csv_text.strip().splitlines()[0]
    for column in (
        "id",
        "incident_id",
        "case_id",
        "historical_rule_id",
        "correction_hash",
        "created_at",
        "status",
        "reason",
        "witness",
        "certificate",
        "evaluator",
        "evaluator_version",
        "case_timestamp",
        "original_value",
        "censoring",
        "unit",
        "correction_domain",
        "historical_rule_version",
        "historical_output",
    ):
        assert column in header


def test_export_results_csv_writes_one_data_row_per_result():
    results = [_analysis_result(id="AN-1", case_id="P001"), _analysis_result(id="AN-2", case_id="P002")]
    csv_text = export_results_csv([_export_entry(result) for result in results])
    lines = csv_text.strip().splitlines()
    assert len(lines) == 3  # header + 2 rows
    assert "P001" in lines[1]
    assert "P002" in lines[2]


def test_export_results_csv_serializes_witness_as_json():
    csv_text = export_results_csv([_export_entry(_analysis_result(witness={"potassium": 4.7}))])
    data_row = csv_text.strip().splitlines()[1]
    assert '"potassium": 4.7' in data_row or '""potassium"": 4.7' in data_row


def test_export_results_csv_leaves_missing_witness_and_certificate_blank():
    csv_text = export_results_csv([_export_entry(_analysis_result(witness=None, certificate=None))])
    reader = csv.DictReader(io.StringIO(csv_text))
    row = next(reader)
    assert row["witness"] == ""
    assert row["certificate"] == ""


def test_export_results_csv_row_is_readable_without_the_app():
    csv_text = export_results_csv([_export_entry(_analysis_result())])
    row = next(csv.DictReader(io.StringIO(csv_text)))
    assert row["original_value"] == "5.2"
    assert row["unit"] == "mmol/L"
    assert row["historical_output"] == "HIGH"
    assert row["historical_rule_version"] == "3"
    assert row["correction_domain"] == '{"potassium": [4.7, 5.0]}'
    assert row["case_timestamp"] == "2026-01-10T10:12:00+00:00"


def test_export_results_csv_defuses_text_a_spreadsheet_would_run_as_a_formula():
    # case_id, unit and historical_output come straight from the lab's own
    # import file, so a crafted export row must not become a live formula.
    result = _analysis_result(case_id='=HYPERLINK("http://evil","x")')
    case = _case().model_copy(update={"id": result.case_id, "unit": "@SUM(A1)", "historical_output": "+cmd"})
    entry = (result, case, build_evidence_package(result=result, case=case, incident=_incident(), rule=_rule()))

    row = next(csv.DictReader(io.StringIO(export_results_csv([entry]))))

    assert row["case_id"] == '\'=HYPERLINK("http://evil","x")'
    assert row["unit"] == "'@SUM(A1)"
    assert row["historical_output"] == "'+cmd"


def test_export_results_csv_keeps_a_negative_value_a_number():
    result = _analysis_result()
    case = _case().model_copy(update={"original_value": -2.1})
    entry = (result, case, build_evidence_package(result=result, case=case, incident=_incident(), rule=_rule()))

    row = next(csv.DictReader(io.StringIO(export_results_csv([entry]))))

    assert row["original_value"] == "-2.1"


def _censored_entry():
    result = _analysis_result(status=MaterialityStatus.NON_REPLAYABLE, reason="censored", witness=None, evaluator="analysis_service")
    case = _case().model_copy(update={"original_value": 2.0, "censoring": "<"})
    incident = _incident(RelativeIntervalCorrection(subtract_min=0.2, subtract_max=0.5))
    return result, case, build_evidence_package(result=result, case=case, incident=incident, rule=_rule())


def test_evidence_for_a_censored_case_shows_the_value_as_reported_and_no_domain():
    _, _, package = _censored_entry()

    assert package.original == {"potassium": "<2.0"}
    assert package.correction_domain is None


def test_export_keeps_a_censored_value_numeric_with_its_sign_in_its_own_column():
    # A script reading original_value as a number mustn't break on "<2.0".
    row = next(csv.DictReader(io.StringIO(export_results_csv([_censored_entry()]))))

    assert (row["original_value"], row["censoring"]) == ("2.0", "<")
    assert row["correction_domain"] == ""


def test_export_leaves_censoring_blank_for_an_exact_value():
    row = next(csv.DictReader(io.StringIO(export_results_csv([_export_entry(_analysis_result())]))))

    assert (row["original_value"], row["censoring"]) == ("5.2", "")


def test_export_writes_a_relative_domain_without_float_noise():
    # 6.27 - 0.2 is 6.069999999999999 in binary floating point; a reviewer
    # opening the file in Excel should see the 6.07 the Case Detail page shows.
    result = _analysis_result()
    case = _case().model_copy(update={"original_value": 6.27})
    incident = _incident(RelativeIntervalCorrection(subtract_min=0.2, subtract_max=0.5))
    entry = (result, case, build_evidence_package(result=result, case=case, incident=incident, rule=_rule()))

    row = next(csv.DictReader(io.StringIO(export_results_csv([entry]))))

    assert row["correction_domain"] == '{"potassium": [5.77, 6.07]}'
