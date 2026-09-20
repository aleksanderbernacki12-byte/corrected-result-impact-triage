from app.domain.corrections import IntervalCorrection, RelativeIntervalCorrection
from app.domain.enums import MaterialityStatus
from app.domain.rules import IntervalRule, IntervalBand
from app.engine.evaluator import evaluate_materiality


def _potassium_rule() -> IntervalRule:
    return IntervalRule(
        field="potassium",
        bands=[
            IntervalBand(label="LOW", max=3.5, max_inclusive=False),
            IntervalBand(label="ROUTINE", min=3.5, min_inclusive=True, max=5.0, max_inclusive=True),
            IntervalBand(label="HIGH", min=5.0, min_inclusive=False, max=6.0, max_inclusive=False),
            IntervalBand(label="CRITICAL", min=6.0, min_inclusive=True),
        ],
    )


def test_domain_inside_same_band_is_immaterial():
    rule = _potassium_rule()
    correction = IntervalCorrection(low=3.9, high=4.2)
    result = evaluate_materiality(historical_decision=rule, correction=correction, original_input=4.4)
    assert result.status == MaterialityStatus.IMMATERIAL
    assert result.certificate["domain"] == [3.9, 4.2]


def test_domain_crossing_one_boundary_is_material():
    rule = _potassium_rule()
    # original 5.2 (HIGH); corrected domain [4.7, 5.0] entirely ROUTINE
    correction = IntervalCorrection(low=4.7, high=5.0)
    result = evaluate_materiality(historical_decision=rule, correction=correction, original_input=5.2)
    assert result.status == MaterialityStatus.MATERIAL


def test_domain_crossing_several_classifications_reports_a_witness():
    rule = _potassium_rule()
    # original 6.4 (CRITICAL); corrected domain [5.9, 6.2] crosses into HIGH
    correction = IntervalCorrection(low=5.9, high=6.2)
    result = evaluate_materiality(historical_decision=rule, correction=correction, original_input=6.4)
    assert result.status == MaterialityStatus.MATERIAL
    assert result.witness == {"potassium": 5.9}


def test_correction_equal_to_a_band_boundary_is_classified_correctly():
    rule = _potassium_rule()
    # domain [5.0, 5.0] sits exactly on the ROUTINE/HIGH boundary; ROUTINE is
    # inclusive there, so the single admissible value is still ROUTINE.
    correction = IntervalCorrection(low=5.0, high=5.0)
    result = evaluate_materiality(historical_decision=rule, correction=correction, original_input=4.9)
    assert result.status == MaterialityStatus.IMMATERIAL


def test_domain_spanning_three_distinct_bands_is_material():
    rule = _potassium_rule()
    # domain [3.0, 5.5] spans LOW, ROUTINE and HIGH; original 4.4 is ROUTINE.
    correction = IntervalCorrection(low=3.0, high=5.5)
    result = evaluate_materiality(historical_decision=rule, correction=correction, original_input=4.4)
    assert result.status == MaterialityStatus.MATERIAL
    assert result.witness["potassium"] in (3.0, 5.5)


def test_correction_touching_boundary_from_the_material_side():
    rule = _potassium_rule()
    # original 4.9 (ROUTINE); domain [5.0, 5.2] is entirely HIGH once it
    # crosses past the inclusive ROUTINE upper bound.
    correction = IntervalCorrection(low=5.01, high=5.2)
    result = evaluate_materiality(historical_decision=rule, correction=correction, original_input=4.9)
    assert result.status == MaterialityStatus.MATERIAL


def test_reason_text_has_no_floating_point_artifacts():
    # 4.22 - 0.5 == 3.7199999999999998 in IEEE754 double precision; the
    # human-readable reason must not leak that binary representation, even
    # though the certificate's structured domain keeps full precision.
    rule = _potassium_rule()
    correction = RelativeIntervalCorrection(subtract_min=0.2, subtract_max=0.5)
    result = evaluate_materiality(historical_decision=rule, correction=correction, original_input=4.22)
    assert result.status == MaterialityStatus.IMMATERIAL
    assert "3.7199999999999998" not in result.reason
    assert "3.72" in result.reason
    assert result.certificate["domain"] == [3.7199999999999998, 4.02]
