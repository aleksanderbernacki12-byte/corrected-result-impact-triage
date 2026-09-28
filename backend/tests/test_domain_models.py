from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from app.domain.corrections import RelativeIntervalCorrection
from app.domain.models import AnalysisResult, HistoricalCase, HistoricalRule, Incident
from app.domain.enums import MaterialityStatus
from app.domain.rules import IntervalBand, IntervalRule


def test_incident_parses_correction_from_a_plain_dict_via_discriminator():
    incident = Incident(
        id="INC-K-001",
        name="Potassium calibration bias",
        analyte="K",
        instrument_id="ANALYZER-7",
        affected_start=datetime(2026, 1, 10, tzinfo=timezone.utc),
        affected_end=datetime(2026, 1, 12, tzinfo=timezone.utc),
        correction={"type": "relative_interval", "subtract_min": 0.2, "subtract_max": 0.5},
    )
    assert isinstance(incident.correction, RelativeIntervalCorrection)
    assert incident.correction.subtract_min == 0.2
    assert incident.status == "OPEN"


def test_historical_case_allows_a_missing_rule_reference():
    case = HistoricalCase(
        id="P004",
        incident_id="INC-K-001",
        patient_ref="SYN-004",
        timestamp=datetime(2026, 1, 10, 10, 15, tzinfo=timezone.utc),
        analyte="K",
        original_value=3.6,
        unit="mmol/L",
        instrument_id="ANALYZER-7",
        historical_rule_id=None,
        historical_output="ROUTINE",
    )
    assert case.historical_rule_id is None


def test_historical_rule_parses_definition_from_a_plain_dict_via_discriminator():
    rule = HistoricalRule(
        id="RULE-K-V3",
        version="3",
        valid_from=datetime(2025, 1, 1, tzinfo=timezone.utc),
        valid_to=None,
        definition={
            "type": "interval",
            "field": "potassium",
            "bands": [
                {"label": "LOW", "max": 3.5, "max_inclusive": False},
                {"label": "ROUTINE", "min": 3.5},
            ],
        },
    )
    assert isinstance(rule.definition, IntervalRule)
    assert rule.definition.label_for(4.0) == "ROUTINE"


def test_analysis_result_carries_both_materiality_and_audit_fields():
    result = AnalysisResult(
        id="AN-1",
        incident_id="INC-K-001",
        case_id="P002",
        historical_rule_id="RULE-K-V3",
        correction_hash="abc123",
        created_at=datetime.now(timezone.utc),
        status=MaterialityStatus.MATERIAL,
        reason="Corrected value 4.7 changes classification from 'HIGH' to 'ROUTINE'",
        witness={"potassium": 4.7},
        evaluator="interval_v1",
        evaluator_version="1.0.0",
    )
    assert result.status == MaterialityStatus.MATERIAL
    assert result.incident_id == "INC-K-001"
    assert result.witness == {"potassium": 4.7}


def _case_with(**overrides) -> HistoricalCase:
    fields = dict(
        id="P1",
        incident_id="INC-1",
        patient_ref="P1",
        timestamp=datetime(2026, 1, 10, 10, tzinfo=timezone.utc),
        analyte="K",
        original_value=2.0,
        unit="mmol/L",
        instrument_id="A-7",
        historical_output="LOW",
    )
    fields.update(overrides)
    return HistoricalCase(**fields)


def test_reported_value_is_the_plain_number_when_not_censored():
    assert _case_with().reported_value == 2.0


def test_reported_value_carries_the_censoring_sign():
    assert _case_with(censoring="<").reported_value == "<2.0"
    assert _case_with(censoring=">=", original_value=100.0).reported_value == ">=100.0"


def test_only_known_censoring_signs_are_accepted():
    with pytest.raises(ValidationError):
        _case_with(censoring="≤")
