from app.domain.corrections import ExactCorrection, IntervalCorrection, RelativeIntervalCorrection
from app.domain.enums import MaterialityStatus
from app.domain.results import MaterialityResult
from app.domain.rules import IntervalRule
from app.engine._formatting import format_value
from app.engine._validation import all_finite

EVALUATOR_NAME = "interval_v1"
EVALUATOR_VERSION = "1.0.0"

_SUPPORTED_CORRECTIONS = (ExactCorrection, IntervalCorrection, RelativeIntervalCorrection)


def _interior_witness(rule: IntervalRule, lo: float, hi: float, original_label: str) -> tuple[float | None, str | None]:
    """A point of [lo, hi] whose band label differs from original_label, or
    (None, None) if every band the domain reaches carries that label."""
    for band in rule.bands:
        if band.label == original_label:
            continue
        start = lo if band.min is None else max(lo, band.min)
        end = hi if band.max is None else min(hi, band.max)
        if start > end:
            continue
        for candidate in (start, end, (start + end) / 2):
            if band.contains(candidate):
                return candidate, band.label
    return None, None


def evaluate_interval(rule: IntervalRule, correction, original_input: float) -> MaterialityResult:
    if not isinstance(correction, _SUPPORTED_CORRECTIONS):
        return MaterialityResult(
            status=MaterialityStatus.INDETERMINATE,
            reason=(
                f"Interval evaluator does not support correction type "
                f"'{type(correction).__name__}'"
            ),
            evaluator=EVALUATOR_NAME,
            evaluator_version=EVALUATOR_VERSION,
        )

    lo, hi = correction.resolve_domain(original_input)

    if not all_finite(original_input, lo, hi):
        return MaterialityResult(
            status=MaterialityStatus.INDETERMINATE,
            reason="Original value or corrected domain is not a finite number (NaN/Infinity)",
            evaluator=EVALUATOR_NAME,
            evaluator_version=EVALUATOR_VERSION,
        )

    original_label = rule.label_for(original_input)
    label_lo = rule.label_for(lo)
    label_hi = rule.label_for(hi)

    if label_lo is None or label_hi is None or original_label is None:
        return MaterialityResult(
            status=MaterialityStatus.INDETERMINATE,
            reason="A domain endpoint falls outside every defined band",
            evaluator=EVALUATOR_NAME,
            evaluator_version=EVALUATOR_VERSION,
        )

    if label_lo != original_label:
        witness_value, witness_label = lo, label_lo
    elif label_hi != original_label:
        witness_value, witness_label = hi, label_hi
    else:
        # Equal endpoint labels don't prove invariance: a label may recur on
        # non-adjacent bands (e.g. "call the clinician" for both critically
        # low and critically high), with a different band in between.
        witness_value, witness_label = _interior_witness(rule, lo, hi, original_label)

    if witness_value is None:
        return MaterialityResult(
            status=MaterialityStatus.IMMATERIAL,
            reason=(
                f"All admissible corrected values in [{format_value(lo)}, {format_value(hi)}] remain "
                f"classified as '{original_label}'"
            ),
            certificate={
                "domain": [lo, hi],
                "label": original_label,
            },
            evaluator=EVALUATOR_NAME,
            evaluator_version=EVALUATOR_VERSION,
        )

    return MaterialityResult(
        status=MaterialityStatus.MATERIAL,
        reason=(
            f"Corrected value {format_value(witness_value)} changes classification from "
            f"'{original_label}' to '{witness_label}'"
        ),
        witness={rule.field: witness_value},
        evaluator=EVALUATOR_NAME,
        evaluator_version=EVALUATOR_VERSION,
    )
