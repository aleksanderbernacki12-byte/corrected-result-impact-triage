from app.domain.corrections import ExactCorrection, IntervalCorrection, RelativeIntervalCorrection
from app.domain.enums import MaterialityStatus
from app.domain.rules import ThresholdRule
from app.engine.evaluator import evaluate_materiality


def _high_rule() -> ThresholdRule:
    return ThresholdRule(
        field="potassium", operator=">", threshold=5.0,
        true_label="HIGH", false_label="NORMAL",
    )


def test_domain_entirely_below_threshold_is_immaterial():
    rule = _high_rule()
    correction = IntervalCorrection(low=3.9, high=4.2)
    result = evaluate_materiality(historical_decision=rule, correction=correction, original_input=4.4)
    assert result.status == MaterialityStatus.IMMATERIAL
    assert result.certificate is not None


def test_domain_entirely_above_threshold_is_immaterial():
    rule = _high_rule()
    correction = IntervalCorrection(low=5.5, high=5.9)
    result = evaluate_materiality(historical_decision=rule, correction=correction, original_input=6.0)
    assert result.status == MaterialityStatus.IMMATERIAL


def test_domain_crossing_threshold_is_material_with_witness():
    rule = _high_rule()
    # original 5.2 -> HIGH; corrected domain [4.7, 5.0] no longer HIGH anywhere
    correction = IntervalCorrection(low=4.7, high=5.0)
    result = evaluate_materiality(historical_decision=rule, correction=correction, original_input=5.2)
    assert result.status == MaterialityStatus.MATERIAL
    assert result.witness is not None
    assert result.witness["potassium"] in (4.7, 5.0)


def test_exact_corrected_value_below_threshold_is_material():
    rule = _high_rule()
    correction = ExactCorrection(corrected_value=4.8)
    result = evaluate_materiality(historical_decision=rule, correction=correction, original_input=5.2)
    assert result.status == MaterialityStatus.MATERIAL
    assert result.witness == {"potassium": 4.8}


def test_exact_corrected_value_same_side_is_immaterial():
    rule = _high_rule()
    correction = ExactCorrection(corrected_value=5.4)
    result = evaluate_materiality(historical_decision=rule, correction=correction, original_input=5.2)
    assert result.status == MaterialityStatus.IMMATERIAL


def test_boundary_exactly_at_exclusive_threshold_flips_the_label():
    # operator ">" means x == threshold is NOT HIGH -> domain touching the
    # boundary from below must be detected as material.
    rule = _high_rule()
    correction = IntervalCorrection(low=5.0, high=5.0)
    result = evaluate_materiality(historical_decision=rule, correction=correction, original_input=5.2)
    assert result.status == MaterialityStatus.MATERIAL
    assert result.witness == {"potassium": 5.0}


def test_boundary_exactly_at_inclusive_threshold_stays_material_free():
    rule = ThresholdRule(
        field="potassium", operator=">=", threshold=5.0,
        true_label="HIGH", false_label="NORMAL",
    )
    correction = IntervalCorrection(low=5.0, high=5.3)
    result = evaluate_materiality(historical_decision=rule, correction=correction, original_input=5.2)
    assert result.status == MaterialityStatus.IMMATERIAL


def test_relative_interval_correction_never_collapses_domain_to_midpoint():
    rule = _high_rule()
    correction = RelativeIntervalCorrection(subtract_min=0.2, subtract_max=0.5)
    result = evaluate_materiality(historical_decision=rule, correction=correction, original_input=5.2)
    assert result.status == MaterialityStatus.MATERIAL
    assert result.certificate is None or "domain" not in result.certificate or result.certificate["domain"] != [4.85, 4.85]


def test_reason_text_has_no_floating_point_artifacts():
    # 4.22 - 0.5 == 3.7199999999999998 in IEEE754 double precision; the
    # human-readable reason must not leak that binary representation.
    rule = _high_rule()
    correction = RelativeIntervalCorrection(subtract_min=0.2, subtract_max=0.5)
    result = evaluate_materiality(historical_decision=rule, correction=correction, original_input=4.22)
    assert result.status == MaterialityStatus.IMMATERIAL
    assert "3.7199999999999998" not in result.reason
    assert "3.72" in result.reason
