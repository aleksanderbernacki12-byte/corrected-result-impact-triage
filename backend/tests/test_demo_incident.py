"""Potassium calibration incident demo cases A-D (PROJECT_CONTEXT.md section 17)."""

from app.domain.corrections import IntervalCorrection
from app.domain.enums import MaterialityStatus
from app.domain.rules import IntervalRule, IntervalBand
from app.engine.evaluator import evaluate_materiality


def potassium_rule() -> IntervalRule:
    # CRITICAL if K >= 6.0
    # HIGH     if 5.0 < K < 6.0
    # ROUTINE  if 3.5 <= K <= 5.0
    # LOW      if K < 3.5
    return IntervalRule(
        field="potassium",
        bands=[
            IntervalBand(label="LOW", max=3.5, max_inclusive=False),
            IntervalBand(label="ROUTINE", min=3.5, min_inclusive=True, max=5.0, max_inclusive=True),
            IntervalBand(label="HIGH", min=5.0, min_inclusive=False, max=6.0, max_inclusive=False),
            IntervalBand(label="CRITICAL", min=6.0, min_inclusive=True),
        ],
    )


def test_case_a_domain_stays_within_routine_is_immaterial():
    rule = potassium_rule()
    correction = IntervalCorrection(low=3.9, high=4.2)
    result = evaluate_materiality(historical_decision=rule, correction=correction, original_input=4.4)
    assert result.status == MaterialityStatus.IMMATERIAL


def test_case_b_domain_leaves_high_is_material():
    rule = potassium_rule()
    correction = IntervalCorrection(low=4.7, high=5.0)
    result = evaluate_materiality(historical_decision=rule, correction=correction, original_input=5.2)
    assert result.status == MaterialityStatus.MATERIAL


def test_case_c_domain_crosses_critical_high_boundary_is_material_with_witness():
    rule = potassium_rule()
    correction = IntervalCorrection(low=5.9, high=6.2)
    result = evaluate_materiality(historical_decision=rule, correction=correction, original_input=6.4)
    assert result.status == MaterialityStatus.MATERIAL
    assert result.witness == {"potassium": 5.9}


def test_case_d_missing_historical_rule_is_non_replayable():
    correction = IntervalCorrection(low=3.1, high=3.4)
    result = evaluate_materiality(historical_decision=None, correction=correction, original_input=3.6)
    assert result.status == MaterialityStatus.NON_REPLAYABLE
