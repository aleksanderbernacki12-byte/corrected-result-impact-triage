from datetime import datetime, timezone

import pytest

from app.domain.corrections import CategoricalCorrection, ExactCorrection, IntervalCorrection, RelativeIntervalCorrection
from app.domain.enums import MaterialityStatus
from app.domain.models import HistoricalCase, HistoricalRule, Incident
from app.domain.rules import IntervalBand, IntervalRule
from app.services.analysis_service import analyze_case, analyze_incident, hash_correction


def _potassium_rule() -> HistoricalRule:
    return HistoricalRule(
        id="RULE-K-V3",
        version="3",
        valid_from=datetime(2025, 1, 1, tzinfo=timezone.utc),
        unit="mmol/L",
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


def _incident(correction=None) -> Incident:
    return Incident(
        id="INC-K-001",
        name="Potassium calibration bias",
        analyte="K",
        instrument_id="ANALYZER-7",
        affected_start=datetime(2026, 1, 10, tzinfo=timezone.utc),
        affected_end=datetime(2026, 1, 12, tzinfo=timezone.utc),
        correction=correction or IntervalCorrection(low=3.9, high=4.2),
    )


def _case(**overrides) -> HistoricalCase:
    fields = dict(
        id="P001",
        incident_id="INC-K-001",
        patient_ref="SYN-001",
        timestamp=datetime(2026, 1, 10, 10, 10, tzinfo=timezone.utc),
        analyte="K",
        original_value=4.4,
        unit="mmol/L",
        instrument_id="ANALYZER-7",
        historical_rule_id="RULE-K-V3",
        historical_output="ROUTINE",
    )
    fields.update(overrides)
    return HistoricalCase(**fields)


def test_analyze_case_returns_a_result_carrying_full_audit_context():
    incident = _incident(IntervalCorrection(low=3.9, high=4.2))
    case = _case()
    rule = _potassium_rule()

    result = analyze_case(case=case, incident=incident, historical_rules=[rule])

    assert result.status == MaterialityStatus.IMMATERIAL
    assert result.incident_id == "INC-K-001"
    assert result.case_id == "P001"
    assert result.historical_rule_id == "RULE-K-V3"
    assert result.correction_hash == hash_correction(incident.correction)
    assert result.id


def test_analyze_case_with_no_rule_reference_is_non_replayable():
    incident = _incident()
    case = _case(historical_rule_id=None)

    result = analyze_case(case=case, incident=incident, historical_rules=[_potassium_rule()])

    assert result.status == MaterialityStatus.NON_REPLAYABLE
    assert result.historical_rule_id is None


def test_analyze_case_with_unresolvable_rule_reference_is_non_replayable():
    incident = _incident()
    case = _case(historical_rule_id="RULE-DOES-NOT-EXIST")

    result = analyze_case(case=case, incident=incident, historical_rules=[_potassium_rule()])

    assert result.status == MaterialityStatus.NON_REPLAYABLE


def test_analyze_case_flags_undocumented_override_as_non_replayable():
    # Recorded historical_output disagrees with reapplying the documented
    # rule to the original value -> the rule can't be trusted to replay this
    # case (Invariant 2: never silently substitute).
    incident = _incident()
    case = _case(original_value=4.4, historical_output="HIGH")  # rule says ROUTINE at 4.4

    result = analyze_case(case=case, incident=incident, historical_rules=[_potassium_rule()])

    assert result.status == MaterialityStatus.NON_REPLAYABLE
    assert "historical_output" in result.reason or "override" in result.reason.lower()


def test_analyze_incident_runs_bulk_analysis_over_all_cases():
    incident = _incident(IntervalCorrection(low=4.7, high=5.0))
    cases = [
        _case(id="P001", original_value=4.4, historical_output="ROUTINE"),
        _case(id="P002", original_value=5.2, historical_output="HIGH"),
    ]

    results = analyze_incident(incident=incident, cases=cases, historical_rules=[_potassium_rule()])

    assert [r.case_id for r in results] == ["P001", "P002"]
    assert all(r.incident_id == "INC-K-001" for r in results)


def test_hash_correction_is_stable_for_equivalent_corrections():
    a = IntervalCorrection(low=4.7, high=5.0)
    b = IntervalCorrection(low=4.7, high=5.0)
    assert hash_correction(a) == hash_correction(b)


def test_hash_correction_differs_for_different_corrections():
    a = IntervalCorrection(low=4.7, high=5.0)
    b = IntervalCorrection(low=4.7, high=5.1)
    assert hash_correction(a) != hash_correction(b)


def test_hash_correction_is_independent_of_set_iteration_order():
    a = CategoricalCorrection(admissible_categories={"SE", "NO", "DK"})
    b = CategoricalCorrection(admissible_categories={"DK", "NO", "SE"})
    assert hash_correction(a) == hash_correction(b)


@pytest.mark.parametrize(
    "correction",
    [
        ExactCorrection(corrected_value=4.0),
        IntervalCorrection(low=3.9, high=4.2),
        RelativeIntervalCorrection(subtract_min=0.2, subtract_max=0.5),
    ],
)
def test_a_censored_case_is_never_replayed(correction):
    # As an exact 4.4 every one of these would be IMMATERIAL ROUTINE.
    case = _case(original_value=4.4, censoring="<")

    result = analyze_case(case=case, incident=_incident(correction), historical_rules=[_potassium_rule()])

    assert result.status == MaterialityStatus.NON_REPLAYABLE
    assert "'<4.4' is censored" in result.reason
    assert "review manually" in result.reason
    assert result.historical_rule_id == "RULE-K-V3"
    assert result.evaluator == "analysis_service"


def test_a_censored_case_without_a_rule_is_still_reported_as_censored():
    case = _case(original_value=10.0, censoring=">", historical_rule_id=None)

    result = analyze_case(case=case, incident=_incident(), historical_rules=[_potassium_rule()])

    assert result.status == MaterialityStatus.NON_REPLAYABLE
    assert "censored" in result.reason
    assert result.historical_rule_id is None
