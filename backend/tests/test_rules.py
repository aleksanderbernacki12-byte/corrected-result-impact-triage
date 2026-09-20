import pytest
from pydantic import ValidationError

from app.domain.rules import ConjunctionCondition, ConjunctionRule, ThresholdRule, IntervalRule, IntervalBand


# --- ThresholdRule -----------------------------------------------------

def test_threshold_rule_strict_greater_than():
    rule = ThresholdRule(
        field="potassium", operator=">", threshold=5.0,
        true_label="HIGH", false_label="NORMAL",
    )
    assert rule.label_for(5.1) == "HIGH"
    assert rule.label_for(4.9) == "NORMAL"


def test_threshold_rule_boundary_is_exclusive_for_strict_operator():
    rule = ThresholdRule(
        field="potassium", operator=">", threshold=5.0,
        true_label="HIGH", false_label="NORMAL",
    )
    assert rule.label_for(5.0) == "NORMAL"


def test_threshold_rule_boundary_is_inclusive_for_gte_operator():
    rule = ThresholdRule(
        field="potassium", operator=">=", threshold=5.0,
        true_label="HIGH", false_label="NORMAL",
    )
    assert rule.label_for(5.0) == "HIGH"


def test_threshold_rule_less_than_operator():
    rule = ThresholdRule(
        field="potassium", operator="<", threshold=3.5,
        true_label="LOW", false_label="NORMAL",
    )
    assert rule.label_for(3.4) == "LOW"
    assert rule.label_for(3.5) == "NORMAL"


def test_threshold_rule_lte_operator_boundary_inclusive():
    rule = ThresholdRule(
        field="potassium", operator="<=", threshold=3.5,
        true_label="LOW", false_label="NORMAL",
    )
    assert rule.label_for(3.5) == "LOW"


def test_threshold_rule_rejects_unknown_operator():
    with pytest.raises(ValidationError):
        ThresholdRule(
            field="potassium", operator="==", threshold=5.0,
            true_label="HIGH", false_label="NORMAL",
        )


# --- IntervalRule --------------------------------------------------------

def _potassium_rule() -> IntervalRule:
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


def test_interval_rule_classifies_each_band():
    rule = _potassium_rule()
    assert rule.label_for(3.0) == "LOW"
    assert rule.label_for(4.4) == "ROUTINE"
    assert rule.label_for(5.5) == "HIGH"
    assert rule.label_for(6.4) == "CRITICAL"


def test_interval_rule_boundaries_follow_explicit_precedence():
    rule = _potassium_rule()
    assert rule.label_for(3.5) == "ROUTINE"  # ROUTINE lower bound inclusive
    assert rule.label_for(5.0) == "ROUTINE"  # ROUTINE upper bound inclusive, HIGH exclusive
    assert rule.label_for(6.0) == "CRITICAL"  # CRITICAL lower bound inclusive, HIGH exclusive


def test_interval_rule_rejects_gap_between_bands():
    with pytest.raises(ValidationError):
        IntervalRule(
            field="potassium",
            bands=[
                IntervalBand(label="LOW", max=3.5, max_inclusive=False),
                # gap: next band starts at 4.0, leaving [3.5, 4.0) undefined
                IntervalBand(label="ROUTINE", min=4.0, min_inclusive=True),
            ],
        )


def test_interval_rule_rejects_overlap_between_bands():
    with pytest.raises(ValidationError):
        IntervalRule(
            field="potassium",
            bands=[
                IntervalBand(label="LOW", max=3.5, max_inclusive=True),
                IntervalBand(label="ROUTINE", min=3.5, min_inclusive=True),
            ],
        )


def test_interval_rule_requires_unbounded_first_and_last_band():
    with pytest.raises(ValidationError):
        IntervalRule(
            field="potassium",
            bands=[
                IntervalBand(label="ROUTINE", min=3.5, max=5.0),
            ],
        )


# --- ConjunctionRule -------------------------------------------------------
# Deliberately a data model only (PROJECT_CONTEXT.md section 6 example: REVIEW
# if potassium > 5.0 AND creatinine > 120). No evaluator exists for this rule
# type yet (that would need a multi-field evaluator contract, out of scope);
# feeding it to evaluate_materiality() correctly falls through to
# INDETERMINATE, not a crash or a false IMMATERIAL (see
# tests/test_replayability.py).

def test_conjunction_rule_can_be_constructed_from_its_conditions():
    rule = ConjunctionRule(
        conditions=[
            ConjunctionCondition(field="potassium", operator=">", threshold=5.0),
            ConjunctionCondition(field="creatinine", operator=">", threshold=120),
        ],
        true_label="REVIEW",
        false_label="NO_REVIEW",
    )
    assert rule.type == "conjunction"
    assert len(rule.conditions) == 2
    assert not hasattr(rule, "label_for")
