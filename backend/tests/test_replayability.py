from pydantic import BaseModel

from app.domain.corrections import IntervalCorrection
from app.domain.enums import MaterialityStatus
from app.engine.evaluator import evaluate_materiality


class _UnknownRule(BaseModel):
    """Stand-in for a decision type the engine has no evaluator for yet
    (e.g. ConjunctionRule / CategoricalRule, out of scope for Phase 1)."""

    type: str = "unknown"


def test_missing_historical_rule_is_non_replayable():
    correction = IntervalCorrection(low=3.1, high=3.4)
    result = evaluate_materiality(historical_decision=None, correction=correction, original_input=3.6)
    assert result.status == MaterialityStatus.NON_REPLAYABLE


def test_unsupported_decision_type_is_indeterminate_not_immaterial():
    correction = IntervalCorrection(low=3.1, high=3.4)
    result = evaluate_materiality(historical_decision=_UnknownRule(), correction=correction, original_input=3.6)
    assert result.status == MaterialityStatus.INDETERMINATE


def test_unsupported_correction_type_is_indeterminate():
    from app.domain.corrections import CategoricalCorrection
    from app.domain.rules import ThresholdRule

    rule = ThresholdRule(field="potassium", operator=">", threshold=5.0, true_label="HIGH", false_label="NORMAL")
    correction = CategoricalCorrection(admissible_categories={"SE", "NO"})
    result = evaluate_materiality(historical_decision=rule, correction=correction, original_input=5.2)
    assert result.status == MaterialityStatus.INDETERMINATE
