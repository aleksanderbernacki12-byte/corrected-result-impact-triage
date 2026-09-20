import pytest
from pydantic import ValidationError

from app.domain.corrections import (
    ExactCorrection,
    IntervalCorrection,
    RelativeIntervalCorrection,
    CategoricalCorrection,
)


def test_exact_correction_resolves_to_a_single_point_domain():
    correction = ExactCorrection(corrected_value=4.8)
    assert correction.resolve_domain(original_value=5.2) == (4.8, 4.8)


def test_interval_correction_resolves_to_its_own_bounds():
    correction = IntervalCorrection(low=4.7, high=5.0)
    assert correction.resolve_domain(original_value=5.2) == (4.7, 5.0)


def test_interval_correction_rejects_low_greater_than_high():
    with pytest.raises(ValidationError):
        IntervalCorrection(low=5.0, high=4.7)


def test_interval_correction_allows_low_equal_high():
    correction = IntervalCorrection(low=5.0, high=5.0)
    assert correction.resolve_domain(original_value=5.0) == (5.0, 5.0)


def test_relative_interval_correction_subtracts_range_from_original():
    # true potassium = reported potassium - [0.2, 0.5]
    correction = RelativeIntervalCorrection(subtract_min=0.2, subtract_max=0.5)
    assert correction.resolve_domain(original_value=5.2) == (4.7, 5.0)


def test_relative_interval_correction_rejects_min_greater_than_max():
    with pytest.raises(ValidationError):
        RelativeIntervalCorrection(subtract_min=0.5, subtract_max=0.2)


def test_relative_interval_correction_domain_never_collapses_to_a_midpoint():
    correction = RelativeIntervalCorrection(subtract_min=0.2, subtract_max=0.5)
    lo, hi = correction.resolve_domain(original_value=5.2)
    assert lo != hi


def test_categorical_correction_stores_admissible_categories():
    correction = CategoricalCorrection(admissible_categories={"SE", "NO"})
    assert correction.admissible_categories == {"SE", "NO"}
    assert not hasattr(correction, "resolve_domain")
