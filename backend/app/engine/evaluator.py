from app.domain.enums import MaterialityStatus
from app.domain.results import MaterialityResult
from app.domain.rules import IntervalRule, ThresholdRule
from app.engine.interval import evaluate_interval
from app.engine.threshold import evaluate_threshold

DISPATCH_EVALUATOR_NAME = "materiality_engine"
DISPATCH_EVALUATOR_VERSION = "1.0.0"


def evaluate_materiality(historical_decision, correction, original_input: float) -> MaterialityResult:
    if historical_decision is None:
        return MaterialityResult(
            status=MaterialityStatus.NON_REPLAYABLE,
            reason="Historical decision rule is unavailable for this case",
            evaluator=DISPATCH_EVALUATOR_NAME,
            evaluator_version=DISPATCH_EVALUATOR_VERSION,
        )

    if isinstance(historical_decision, ThresholdRule):
        return evaluate_threshold(historical_decision, correction, original_input)

    if isinstance(historical_decision, IntervalRule):
        return evaluate_interval(historical_decision, correction, original_input)

    decision_type = getattr(historical_decision, "type", type(historical_decision).__name__)
    return MaterialityResult(
        status=MaterialityStatus.INDETERMINATE,
        reason=f"No evaluator is implemented for historical decision type '{decision_type}'",
        evaluator=DISPATCH_EVALUATOR_NAME,
        evaluator_version=DISPATCH_EVALUATOR_VERSION,
    )
