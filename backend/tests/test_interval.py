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


# A label can recur on non-adjacent bands (e.g. "call the clinician" for both
# critically low and critically high), so the label is not monotonic in x and
# equal endpoint labels don't prove invariance over the whole domain.

def _call_rule() -> IntervalRule:
    return IntervalRule(
        field="potassium",
        bands=[
            IntervalBand(label="CALL", max=3.0, max_inclusive=False),
            IntervalBand(label="NO_CALL", min=3.0, min_inclusive=True, max=6.0, max_inclusive=False),
            IntervalBand(label="CALL", min=6.0, min_inclusive=True),
        ],
    )


def test_a_domain_spanning_a_different_middle_band_is_material_even_when_both_ends_agree():
    result = evaluate_materiality(_call_rule(), IntervalCorrection(low=2.5, high=6.5), 6.2)

    assert result.status == MaterialityStatus.MATERIAL
    witness = result.witness["potassium"]
    assert 2.5 <= witness <= 6.5
    assert _call_rule().label_for(witness) == "NO_CALL"


def test_a_repeated_label_domain_that_stays_inside_one_band_is_still_immaterial():
    result = evaluate_materiality(_call_rule(), RelativeIntervalCorrection(subtract_min=0.1, subtract_max=0.3), 7.0)

    assert result.status == MaterialityStatus.IMMATERIAL


def test_a_middle_band_touched_only_at_its_excluded_boundary_is_not_a_witness():
    # [2.0, 3.0] reaches 3.0, which belongs to NO_CALL (min inclusive), so this
    # one must be MATERIAL; but a domain ending just below 3.0 must not be.
    touching = evaluate_materiality(_call_rule(), IntervalCorrection(low=2.0, high=3.0), 2.5)
    below = evaluate_materiality(_call_rule(), IntervalCorrection(low=2.0, high=2.99), 2.5)

    assert touching.status == MaterialityStatus.MATERIAL
    assert below.status == MaterialityStatus.IMMATERIAL
