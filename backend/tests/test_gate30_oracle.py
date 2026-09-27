"""Gate 30 section 4: an independent, brute-force reference evaluator for
ThresholdRule/IntervalRule, used ONLY here to check the production
evaluator's core design claim - that checking just the two domain endpoints
(lo, hi) is sufficient to prove materiality, because band/threshold labels
are monotonic in x. The oracle instead densely samples the whole [lo, hi]
domain and majority-votes on whether any sampled point disagrees with the
original label. If the endpoint-only shortcut were ever wrong (e.g. a label
that isn't actually monotonic), a dense enough sample would catch it here
even though the two evaluators' unit tests wouldn't.
"""

import math

from hypothesis import given, settings, strategies as st

from app.domain.corrections import ExactCorrection, IntervalCorrection, RelativeIntervalCorrection
from app.domain.enums import MaterialityStatus
from app.domain.rules import IntervalBand, IntervalRule, ThresholdRule
from app.engine.evaluator import evaluate_materiality

SAMPLES_PER_DOMAIN = 2000


def oracle_materiality(rule, correction, original_input: float) -> MaterialityStatus:
    """Ground truth by exhaustive (dense) sampling instead of the
    production shortcut of checking only the two domain endpoints."""
    lo, hi = correction.resolve_domain(original_input)
    if not all(math.isfinite(v) for v in (original_input, lo, hi)):
        return MaterialityStatus.INDETERMINATE

    original_label = rule.label_for(original_input)
    if lo > hi:
        lo, hi = hi, lo

    if lo == hi:
        sample_points = [lo]
    else:
        step = (hi - lo) / (SAMPLES_PER_DOMAIN - 1)
        sample_points = [lo + step * i for i in range(SAMPLES_PER_DOMAIN)]
        sample_points[-1] = hi  # avoid float accumulation drift missing the exact endpoint
        # An evenly spaced grid can step over a band narrower than its step.
        # Adding every band boundary inside the domain, then the midpoint of
        # each neighbouring pair, puts at least one sample in every band the
        # domain reaches.
        if isinstance(rule, IntervalRule):
            all_boundaries = [band.min for band in rule.bands if band.min is not None]
        else:
            all_boundaries = [rule.threshold]
        boundaries = [b for b in all_boundaries if lo <= b <= hi]
        points = sorted(set(sample_points + boundaries))
        sample_points = points + [(a + b) / 2 for a, b in zip(points, points[1:])]

    labels = {rule.label_for(x) for x in sample_points}
    if labels == {original_label}:
        return MaterialityStatus.IMMATERIAL
    return MaterialityStatus.MATERIAL


# --- Hypothesis strategies ---------------------------------------------------

_finite_floats = st.floats(
    min_value=-1000.0, max_value=1000.0, allow_nan=False, allow_infinity=False, width=32
)


@st.composite
def threshold_rules(draw):
    operator = draw(st.sampled_from([">", ">=", "<", "<="]))
    threshold = draw(_finite_floats)
    return ThresholdRule(field="x", operator=operator, threshold=threshold, true_label="A", false_label="B")


@st.composite
def interval_rules(draw):
    n_boundaries = draw(st.integers(min_value=1, max_value=4))
    raw = draw(
        st.lists(
            st.floats(min_value=-500.0, max_value=500.0, allow_nan=False, allow_infinity=False, width=32),
            min_size=n_boundaries,
            max_size=n_boundaries,
            unique=True,
        )
    )
    boundaries = sorted(raw)
    bands = []
    for i in range(len(boundaries) + 1):
        lo = boundaries[i - 1] if i > 0 else None
        hi = boundaries[i] if i < len(boundaries) else None
        bands.append(
            IntervalBand(
                # A small alphabet lets a label recur on non-adjacent bands,
                # which real rules do (e.g. CALL for both critically low and high).
                label=draw(st.sampled_from(["A", "B", "C"])),
                min=lo,
                min_inclusive=True,
                max=hi,
                max_inclusive=(i == len(boundaries)),
            )
        )
    return IntervalRule(field="x", bands=bands)


@st.composite
def corrections(draw):
    kind = draw(st.sampled_from(["exact", "interval", "relative"]))
    if kind == "exact":
        return draw(_finite_floats.map(lambda v: ExactCorrection(corrected_value=v)))
    if kind == "interval":
        a, b = draw(_finite_floats), draw(_finite_floats)
        lo, hi = min(a, b), max(a, b)
        return IntervalCorrection(low=lo, high=hi)
    a, b = draw(_finite_floats), draw(_finite_floats)
    subtract_min, subtract_max = min(a, b), max(a, b)
    return RelativeIntervalCorrection(subtract_min=subtract_min, subtract_max=subtract_max)


# --- Property tests -----------------------------------------------------------


@settings(max_examples=500)
@given(rule=threshold_rules(), correction=corrections(), original_input=_finite_floats)
def test_threshold_evaluator_matches_brute_force_oracle(rule, correction, original_input):
    production = evaluate_materiality(rule, correction, original_input)
    oracle = oracle_materiality(rule, correction, original_input)
    assert production.status == oracle, (
        f"production={production.status} oracle={oracle} rule={rule} correction={correction} x={original_input}"
    )


@settings(max_examples=500)
@given(rule=interval_rules(), correction=corrections(), original_input=_finite_floats)
def test_interval_evaluator_matches_brute_force_oracle(rule, correction, original_input):
    production = evaluate_materiality(rule, correction, original_input)
    oracle = oracle_materiality(rule, correction, original_input)
    assert production.status == oracle, (
        f"production={production.status} oracle={oracle} rule={rule} correction={correction} x={original_input}"
    )
