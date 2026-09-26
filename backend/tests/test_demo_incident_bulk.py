"""Potassium calibration incident (PROJECT_CONTEXT.md section 17), run
end-to-end through Incident/HistoricalCase/HistoricalRule/analyze_incident
rather than by calling the evaluator directly (see tests/test_demo_incident.py
for the Phase 1, evaluator-level version of the same four cases)."""

from datetime import datetime, timezone

from app.domain.corrections import RelativeIntervalCorrection
from app.domain.enums import MaterialityStatus
from app.domain.models import HistoricalCase, HistoricalRule, Incident
from app.domain.rules import IntervalBand, IntervalRule
from app.services.analysis_service import analyze_incident

INCIDENT = Incident(
    id="INC-K-001",
    name="Potassium calibration bias",
    analyte="K",
    instrument_id="ANALYZER-7",
    affected_start=datetime(2026, 1, 10, tzinfo=timezone.utc),
    affected_end=datetime(2026, 1, 12, tzinfo=timezone.utc),
    # true potassium = reported potassium - [0.2, 0.5] mmol/L
    correction=RelativeIntervalCorrection(subtract_min=0.2, subtract_max=0.5),
)

RULE = HistoricalRule(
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


def _case(case_id: str, original_value: float, historical_output: str, historical_rule_id: str | None) -> HistoricalCase:
    return HistoricalCase(
        id=case_id,
        incident_id="INC-K-001",
        patient_ref=f"SYN-{case_id}",
        timestamp=datetime(2026, 1, 10, 10, 10, tzinfo=timezone.utc),
        analyte="K",
        original_value=original_value,
        unit="mmol/L",
        instrument_id="ANALYZER-7",
        historical_rule_id=historical_rule_id,
        historical_output=historical_output,
    )


def test_potassium_incident_end_to_end_matches_all_four_demo_cases():
    # Note: cases A-C use reported = domain[1] + subtract_min so that
    # reported - [0.2, 0.5] reproduces the exact domains from section 17.
    cases = [
        _case("A", original_value=4.4, historical_output="ROUTINE", historical_rule_id="RULE-K-V3"),   # domain [3.9, 4.2]
        _case("B", original_value=5.2, historical_output="HIGH", historical_rule_id="RULE-K-V3"),      # domain [4.7, 5.0]
        _case("C", original_value=6.4, historical_output="CRITICAL", historical_rule_id="RULE-K-V3"),  # domain [5.9, 6.2]
        _case("D", original_value=3.6, historical_output="ROUTINE", historical_rule_id=None),          # rule missing
    ]

    results = analyze_incident(incident=INCIDENT, cases=cases, historical_rules=[RULE])
    by_case = {r.case_id: r for r in results}

    assert by_case["A"].status == MaterialityStatus.IMMATERIAL
    assert by_case["B"].status == MaterialityStatus.MATERIAL
    assert by_case["C"].status == MaterialityStatus.MATERIAL
    assert by_case["C"].witness == {"potassium": 5.9}
    assert by_case["D"].status == MaterialityStatus.NON_REPLAYABLE

    statuses = {r.status for r in results}
    assert statuses == {
        MaterialityStatus.IMMATERIAL,
        MaterialityStatus.MATERIAL,
        MaterialityStatus.NON_REPLAYABLE,
    }
