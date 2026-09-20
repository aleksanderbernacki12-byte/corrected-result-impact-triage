"""Gate 30: MVP Validation & Red Team.

Adversarial tests whose sole purpose is trying to produce a false
IMMATERIAL, or any other kill-criterion violation from
PROJECT_CONTEXT.md's own invariants. See docs/GATE_30_REPORT.md for the
full write-up of what these found.
"""

import math

import pytest
from pydantic import ValidationError

from app.domain.corrections import (
    CategoricalCorrection,
    ExactCorrection,
    IntervalCorrection,
    RelativeIntervalCorrection,
)
from app.domain.enums import MaterialityStatus
from app.domain.models import HistoricalCase, HistoricalRule, Incident
from app.domain.rules import ConjunctionRule, ConjunctionCondition, IntervalBand, IntervalRule, ThresholdRule
from app.engine.evaluator import evaluate_materiality
from app.services.analysis_service import analyze_case
from app.services.import_service import parse_cases_csv

import io


def make_interval_rule() -> IntervalRule:
    return IntervalRule(
        field="potassium",
        bands=[
            IntervalBand(label="LOW", min=None, max=3.5, max_inclusive=False),
            IntervalBand(label="ROUTINE", min=3.5, min_inclusive=True, max=5.0, max_inclusive=True),
            IntervalBand(label="HIGH", min=5.0, min_inclusive=False, max=6.0, max_inclusive=False),
            IntervalBand(label="CRITICAL", min=6.0, min_inclusive=True, max=None),
        ],
    )


def make_threshold_rule() -> ThresholdRule:
    return ThresholdRule(field="potassium", operator=">", threshold=5.0, true_label="HIGH", false_label="ROUTINE")


# ---------------------------------------------------------------------------
# 1. NaN / non-finite domains must never produce IMMATERIAL (fail closed)
# ---------------------------------------------------------------------------


class TestNonFiniteDomainsFailClosed:
    def test_nan_original_value_with_relative_interval_correction_is_not_immaterial_interval(self):
        rule = make_interval_rule()
        correction = RelativeIntervalCorrection(subtract_min=0.2, subtract_max=0.5)

        result = evaluate_materiality(rule, correction, float("nan"))

        assert result.status != MaterialityStatus.IMMATERIAL
        assert result.status == MaterialityStatus.INDETERMINATE

    def test_nan_original_value_with_relative_interval_correction_is_not_immaterial_threshold(self):
        rule = make_threshold_rule()
        correction = RelativeIntervalCorrection(subtract_min=0.2, subtract_max=0.5)

        result = evaluate_materiality(rule, correction, float("nan"))

        assert result.status != MaterialityStatus.IMMATERIAL
        assert result.status == MaterialityStatus.INDETERMINATE

    def test_nan_corrected_value_via_exact_correction_is_not_immaterial(self):
        rule = make_interval_rule()
        correction = ExactCorrection(corrected_value=float("nan"))

        result = evaluate_materiality(rule, correction, 4.4)

        assert result.status != MaterialityStatus.IMMATERIAL
        assert result.status == MaterialityStatus.INDETERMINATE

    def test_infinite_original_value_is_not_immaterial(self):
        rule = make_interval_rule()
        correction = RelativeIntervalCorrection(subtract_min=0.2, subtract_max=0.5)

        result = evaluate_materiality(rule, correction, float("inf"))

        assert result.status != MaterialityStatus.IMMATERIAL
        assert result.status == MaterialityStatus.INDETERMINATE

    def test_blank_original_value_cell_in_csv_import_does_not_reach_immaterial_end_to_end(self):
        """The realistic, low-effort attack vector: a single blank cell in an
        imported CSV. pandas turns it into NaN; Pydantic's float field
        accepts NaN silently; the full analyze_case() pipeline must still
        never emit IMMATERIAL for it."""
        csv_text = (
            "case_id,timestamp,analyte,original_value,unit,instrument_id,method_id,"
            "historical_rule_id,historical_output\n"
            "BAD1,2026-01-10T10:10:00Z,K,,mmol/L,ANALYZER-7,METHOD-K-01,RULE-K-V3,LOW\n"
        )
        cases = parse_cases_csv(io.StringIO(csv_text), incident_id="INC-TEST")
        assert math.isnan(cases[0].original_value)  # confirms the injection path is real

        rule = HistoricalRule(
            id="RULE-K-V3",
            version="3",
            valid_from="2025-01-01T00:00:00Z",
            definition=make_interval_rule(),
        )
        incident = Incident(
            id="INC-TEST",
            name="test",
            analyte="K",
            instrument_id="ANALYZER-7",
            affected_start="2026-01-01T00:00:00Z",
            affected_end="2026-01-02T00:00:00Z",
            correction=RelativeIntervalCorrection(subtract_min=0.2, subtract_max=0.5),
        )

        result = analyze_case(case=cases[0], incident=incident, historical_rules=[rule])

        assert result.status != MaterialityStatus.IMMATERIAL


# ---------------------------------------------------------------------------
# 2. Unit mismatches must never be silently compared
# ---------------------------------------------------------------------------


class TestUnitMismatchFailsClosed:
    def test_case_unit_mismatching_rule_unit_is_non_replayable_not_evaluated(self):
        rule_definition = make_interval_rule()
        rule = HistoricalRule(
            id="RULE-K-V3",
            version="3",
            valid_from="2025-01-01T00:00:00Z",
            unit="mmol/L",
            definition=rule_definition,
        )
        incident = Incident(
            id="INC-UNIT",
            name="unit mismatch test",
            analyte="K",
            instrument_id="ANALYZER-7",
            affected_start="2026-01-01T00:00:00Z",
            affected_end="2026-01-02T00:00:00Z",
            correction=RelativeIntervalCorrection(subtract_min=0.2, subtract_max=0.5),
        )
        case = HistoricalCase(
            id="C-MGDL",
            incident_id="INC-UNIT",
            patient_ref="C-MGDL",
            timestamp="2026-01-10T10:10:00Z",
            analyte="K",
            original_value=4.4,
            unit="mg/dL",  # wrong unit for a rule calibrated in mmol/L
            instrument_id="ANALYZER-7",
            historical_rule_id="RULE-K-V3",
            historical_output="ROUTINE",
        )

        result = analyze_case(case=case, incident=incident, historical_rules=[rule])

        assert result.status == MaterialityStatus.NON_REPLAYABLE
        assert "unit" in result.reason.lower()

    def test_matching_units_are_evaluated_normally(self):
        rule_definition = make_interval_rule()
        rule = HistoricalRule(
            id="RULE-K-V3",
            version="3",
            valid_from="2025-01-01T00:00:00Z",
            unit="mmol/L",
            definition=rule_definition,
        )
        incident = Incident(
            id="INC-UNIT-OK",
            name="unit match test",
            analyte="K",
            instrument_id="ANALYZER-7",
            affected_start="2026-01-01T00:00:00Z",
            affected_end="2026-01-02T00:00:00Z",
            correction=RelativeIntervalCorrection(subtract_min=0.2, subtract_max=0.5),
        )
        case = HistoricalCase(
            id="C-OK",
            incident_id="INC-UNIT-OK",
            patient_ref="C-OK",
            timestamp="2026-01-10T10:10:00Z",
            analyte="K",
            original_value=4.4,
            unit="mmol/L",
            instrument_id="ANALYZER-7",
            historical_rule_id="RULE-K-V3",
            historical_output="ROUTINE",
        )

        result = analyze_case(case=case, incident=incident, historical_rules=[rule])

        assert result.status == MaterialityStatus.IMMATERIAL

    def test_unit_comparison_is_whitespace_and_case_insensitive(self):
        rule_definition = make_interval_rule()
        rule = HistoricalRule(
            id="RULE-K-V3",
            version="3",
            valid_from="2025-01-01T00:00:00Z",
            unit="mmol/L",
            definition=rule_definition,
        )
        incident = Incident(
            id="INC-UNIT-CASE",
            name="unit case test",
            analyte="K",
            instrument_id="ANALYZER-7",
            affected_start="2026-01-01T00:00:00Z",
            affected_end="2026-01-02T00:00:00Z",
            correction=RelativeIntervalCorrection(subtract_min=0.2, subtract_max=0.5),
        )
        case = HistoricalCase(
            id="C-CASE",
            incident_id="INC-UNIT-CASE",
            patient_ref="C-CASE",
            timestamp="2026-01-10T10:10:00Z",
            analyte="K",
            original_value=4.4,
            unit=" MMOL/L ",
            instrument_id="ANALYZER-7",
            historical_rule_id="RULE-K-V3",
            historical_output="ROUTINE",
        )

        result = analyze_case(case=case, incident=incident, historical_rules=[rule])

        assert result.status == MaterialityStatus.IMMATERIAL

    def test_rule_without_declared_unit_still_evaluates_normally(self):
        """Backward compatibility: rules created before the unit field
        existed (unit=None) skip the check rather than refusing everything."""
        rule_definition = make_interval_rule()
        rule = HistoricalRule(
            id="RULE-K-V3",
            version="3",
            valid_from="2025-01-01T00:00:00Z",
            definition=rule_definition,
        )
        incident = Incident(
            id="INC-NOUNIT",
            name="no declared unit",
            analyte="K",
            instrument_id="ANALYZER-7",
            affected_start="2026-01-01T00:00:00Z",
            affected_end="2026-01-02T00:00:00Z",
            correction=RelativeIntervalCorrection(subtract_min=0.2, subtract_max=0.5),
        )
        case = HistoricalCase(
            id="C-NOUNIT",
            incident_id="INC-NOUNIT",
            patient_ref="C-NOUNIT",
            timestamp="2026-01-10T10:10:00Z",
            analyte="K",
            original_value=4.4,
            unit="mg/dL",
            instrument_id="ANALYZER-7",
            historical_rule_id="RULE-K-V3",
            historical_output="ROUTINE",
        )

        result = analyze_case(case=case, incident=incident, historical_rules=[rule])

        assert result.status == MaterialityStatus.IMMATERIAL


# ---------------------------------------------------------------------------
# 3. Rule validity windows must be honored against the case's own timestamp
# ---------------------------------------------------------------------------


class TestRuleValidityWindow:
    def test_case_timestamp_before_rule_valid_from_is_non_replayable(self):
        rule = HistoricalRule(
            id="RULE-K-V4",
            version="4",
            valid_from="2026-02-01T00:00:00Z",  # rule starts AFTER the case's timestamp
            valid_to=None,
            unit="mmol/L",
            definition=make_interval_rule(),
        )
        incident = Incident(
            id="INC-WINDOW",
            name="window test",
            analyte="K",
            instrument_id="ANALYZER-7",
            affected_start="2026-01-01T00:00:00Z",
            affected_end="2026-03-01T00:00:00Z",
            correction=RelativeIntervalCorrection(subtract_min=0.2, subtract_max=0.5),
        )
        case = HistoricalCase(
            id="C-EARLY",
            incident_id="INC-WINDOW",
            patient_ref="C-EARLY",
            timestamp="2026-01-10T10:10:00Z",  # before rule.valid_from
            analyte="K",
            original_value=4.4,
            unit="mmol/L",
            instrument_id="ANALYZER-7",
            historical_rule_id="RULE-K-V4",
            historical_output="ROUTINE",
        )

        result = analyze_case(case=case, incident=incident, historical_rules=[rule])

        assert result.status == MaterialityStatus.NON_REPLAYABLE

    def test_case_timestamp_after_rule_valid_to_is_non_replayable(self):
        rule = HistoricalRule(
            id="RULE-K-V3",
            version="3",
            valid_from="2025-01-01T00:00:00Z",
            valid_to="2026-01-05T00:00:00Z",  # rule retired BEFORE the case's timestamp
            unit="mmol/L",
            definition=make_interval_rule(),
        )
        incident = Incident(
            id="INC-WINDOW2",
            name="window test 2",
            analyte="K",
            instrument_id="ANALYZER-7",
            affected_start="2026-01-01T00:00:00Z",
            affected_end="2026-03-01T00:00:00Z",
            correction=RelativeIntervalCorrection(subtract_min=0.2, subtract_max=0.5),
        )
        case = HistoricalCase(
            id="C-LATE",
            incident_id="INC-WINDOW2",
            patient_ref="C-LATE",
            timestamp="2026-01-10T10:10:00Z",  # after rule.valid_to
            analyte="K",
            original_value=4.4,
            unit="mmol/L",
            instrument_id="ANALYZER-7",
            historical_rule_id="RULE-K-V3",
            historical_output="ROUTINE",
        )

        result = analyze_case(case=case, incident=incident, historical_rules=[rule])

        assert result.status == MaterialityStatus.NON_REPLAYABLE

    def test_case_timestamp_inside_rule_window_evaluates_normally(self):
        rule = HistoricalRule(
            id="RULE-K-V3",
            version="3",
            valid_from="2025-01-01T00:00:00Z",
            valid_to="2026-06-01T00:00:00Z",
            unit="mmol/L",
            definition=make_interval_rule(),
        )
        incident = Incident(
            id="INC-WINDOW3",
            name="window test 3",
            analyte="K",
            instrument_id="ANALYZER-7",
            affected_start="2026-01-01T00:00:00Z",
            affected_end="2026-03-01T00:00:00Z",
            correction=RelativeIntervalCorrection(subtract_min=0.2, subtract_max=0.5),
        )
        case = HistoricalCase(
            id="C-INSIDE",
            incident_id="INC-WINDOW3",
            patient_ref="C-INSIDE",
            timestamp="2026-01-10T10:10:00Z",
            analyte="K",
            original_value=4.4,
            unit="mmol/L",
            instrument_id="ANALYZER-7",
            historical_rule_id="RULE-K-V3",
            historical_output="ROUTINE",
        )

        result = analyze_case(case=case, incident=incident, historical_rules=[rule])

        assert result.status == MaterialityStatus.IMMATERIAL


# ---------------------------------------------------------------------------
# 4. Threshold boundary matrix
# ---------------------------------------------------------------------------


class TestThresholdBoundaries:
    def test_domain_entirely_below_threshold_exclusive_is_immaterial(self):
        rule = ThresholdRule(field="k", operator=">", threshold=5.0, true_label="HIGH", false_label="ROUTINE")
        correction = IntervalCorrection(low=3.0, high=4.0)
        result = evaluate_materiality(rule, correction, 3.5)
        assert result.status == MaterialityStatus.IMMATERIAL

    def test_domain_entirely_above_threshold_exclusive_is_immaterial(self):
        rule = ThresholdRule(field="k", operator=">", threshold=5.0, true_label="HIGH", false_label="ROUTINE")
        correction = IntervalCorrection(low=6.0, high=7.0)
        result = evaluate_materiality(rule, correction, 6.5)
        assert result.status == MaterialityStatus.IMMATERIAL

    def test_domain_touches_threshold_exactly_exclusive_operator_is_material(self):
        # operator is >, so touching exactly at 5.0 does NOT cross to true_label - value AT 5.0 is false_label,
        # domain (4.0, 5.0) never exceeds -> IMMATERIAL. Confirm boundary point itself does not flip.
        rule = ThresholdRule(field="k", operator=">", threshold=5.0, true_label="HIGH", false_label="ROUTINE")
        correction = IntervalCorrection(low=4.0, high=5.0)
        result = evaluate_materiality(rule, correction, 4.5)
        assert result.status == MaterialityStatus.IMMATERIAL
        assert result.certificate["label"] == "ROUTINE"

    def test_domain_crosses_threshold_is_material(self):
        rule = ThresholdRule(field="k", operator=">", threshold=5.0, true_label="HIGH", false_label="ROUTINE")
        correction = IntervalCorrection(low=4.5, high=5.5)
        result = evaluate_materiality(rule, correction, 5.0)
        assert result.status == MaterialityStatus.MATERIAL

    def test_inclusive_threshold_operator_boundary(self):
        rule = ThresholdRule(field="k", operator=">=", threshold=5.0, true_label="HIGH", false_label="ROUTINE")
        # domain [4.9, 5.0]: at exactly 5.0, >= flips to true_label -> MATERIAL
        correction = IntervalCorrection(low=4.9, high=5.0)
        result = evaluate_materiality(rule, correction, 4.95)
        assert result.status == MaterialityStatus.MATERIAL

    def test_exclusive_threshold_operator_boundary_does_not_flip(self):
        rule = ThresholdRule(field="k", operator=">", threshold=5.0, true_label="HIGH", false_label="ROUTINE")
        # domain [4.9, 5.0]: at exactly 5.0, > does NOT flip (5.0 > 5.0 is False) -> stays false_label -> IMMATERIAL
        correction = IntervalCorrection(low=4.9, high=5.0)
        result = evaluate_materiality(rule, correction, 4.95)
        assert result.status == MaterialityStatus.IMMATERIAL


# ---------------------------------------------------------------------------
# 5. Interval boundary matrix
# ---------------------------------------------------------------------------


class TestIntervalBoundaries:
    def test_domain_fully_inside_one_class_is_immaterial(self):
        rule = make_interval_rule()
        correction = IntervalCorrection(low=4.0, high=4.5)
        result = evaluate_materiality(rule, correction, 4.2)
        assert result.status == MaterialityStatus.IMMATERIAL
        assert result.certificate["label"] == "ROUTINE"

    def test_domain_crosses_one_boundary_is_material(self):
        rule = make_interval_rule()
        correction = IntervalCorrection(low=4.8, high=5.2)
        result = evaluate_materiality(rule, correction, 5.0)
        assert result.status == MaterialityStatus.MATERIAL

    def test_domain_crosses_multiple_classes_is_material(self):
        rule = make_interval_rule()
        correction = IntervalCorrection(low=3.0, high=6.5)
        result = evaluate_materiality(rule, correction, 4.5)
        assert result.status == MaterialityStatus.MATERIAL

    def test_value_exactly_on_interval_boundary_inclusive_side(self):
        rule = make_interval_rule()
        # 5.0 is inclusive-max of ROUTINE and exclusive-min of HIGH
        assert rule.label_for(5.0) == "ROUTINE"
        assert rule.label_for(5.0000001) == "HIGH"

    def test_domain_endpoint_exactly_on_shared_boundary_stays_immaterial(self):
        rule = make_interval_rule()
        correction = IntervalCorrection(low=4.5, high=5.0)
        result = evaluate_materiality(rule, correction, 4.8)
        assert result.status == MaterialityStatus.IMMATERIAL
        assert result.certificate["label"] == "ROUTINE"


# ---------------------------------------------------------------------------
# 6. Missing historical semantics -> NON_REPLAYABLE, never a silent fallback
# ---------------------------------------------------------------------------


class TestMissingHistoricalSemantics:
    def test_no_historical_rule_id_is_non_replayable(self):
        result = evaluate_materiality(None, RelativeIntervalCorrection(subtract_min=0.2, subtract_max=0.5), 4.4)
        assert result.status == MaterialityStatus.NON_REPLAYABLE

    def test_historical_rule_id_pointing_to_unknown_rule_is_non_replayable_not_current_rule(self):
        current_rule = make_interval_rule()  # simulates "the current rule" that must NOT be substituted
        incident = Incident(
            id="INC-MISSING",
            name="missing rule test",
            analyte="K",
            instrument_id="ANALYZER-7",
            affected_start="2026-01-01T00:00:00Z",
            affected_end="2026-01-02T00:00:00Z",
            correction=RelativeIntervalCorrection(subtract_min=0.2, subtract_max=0.5),
        )
        case = HistoricalCase(
            id="C-MISSING",
            incident_id="INC-MISSING",
            patient_ref="C-MISSING",
            timestamp="2026-01-10T10:10:00Z",
            analyte="K",
            original_value=4.4,
            unit="mmol/L",
            instrument_id="ANALYZER-7",
            historical_rule_id="RULE-DOES-NOT-EXIST",
            historical_output="ROUTINE",
        )
        # note: historical_rules list intentionally does NOT contain RULE-DOES-NOT-EXIST,
        # and does NOT contain any rule the engine could mistake for "the current one"
        result = analyze_case(case=case, incident=incident, historical_rules=[])
        assert result.status == MaterialityStatus.NON_REPLAYABLE


# ---------------------------------------------------------------------------
# 7. Unsupported rule/correction combinations -> INDETERMINATE, never IMMATERIAL
# ---------------------------------------------------------------------------


class TestUnsupportedSemantics:
    def test_conjunction_rule_is_indeterminate_not_immaterial(self):
        rule = ConjunctionRule(
            conditions=[ConjunctionCondition(field="potassium", operator=">", threshold=5.0)],
            true_label="REVIEW",
            false_label="NO_REVIEW",
        )
        result = evaluate_materiality(rule, RelativeIntervalCorrection(subtract_min=0.2, subtract_max=0.5), 4.4)
        assert result.status == MaterialityStatus.INDETERMINATE

    def test_categorical_correction_against_threshold_rule_is_indeterminate(self):
        rule = make_threshold_rule()
        correction = CategoricalCorrection(admissible_categories={"A", "B"})
        result = evaluate_materiality(rule, correction, 4.4)
        assert result.status == MaterialityStatus.INDETERMINATE

    def test_categorical_correction_against_interval_rule_is_indeterminate(self):
        rule = make_interval_rule()
        correction = CategoricalCorrection(admissible_categories={"A", "B"})
        result = evaluate_materiality(rule, correction, 4.4)
        assert result.status == MaterialityStatus.INDETERMINATE

    def test_empty_categorical_domain_does_not_crash_and_is_indeterminate(self):
        rule = make_interval_rule()
        correction = CategoricalCorrection(admissible_categories=set())
        result = evaluate_materiality(rule, correction, 4.4)
        assert result.status == MaterialityStatus.INDETERMINATE

    def test_domain_endpoint_outside_every_band_is_indeterminate_not_immaterial(self):
        """IntervalRule's own validator forbids gaps, so label_for() can never
        legitimately return None for a finite x once construction succeeds.
        Exercise evaluate_interval's defensive "endpoint outside every band"
        branch directly with a duck-typed stand-in rule, proving that branch
        resolves to INDETERMINATE (not IMMATERIAL) if it's ever reached -
        e.g. by a future rule type with non-total bands."""
        from app.engine.interval import evaluate_interval

        class _NonTotalRule:
            field = "k"

            def label_for(self, x: float) -> str | None:
                return None

        result = evaluate_interval(_NonTotalRule(), IntervalCorrection(low=-1.0, high=1.0), 0.5)
        assert result.status == MaterialityStatus.INDETERMINATE
        assert result.status != MaterialityStatus.IMMATERIAL


# ---------------------------------------------------------------------------
# 8. Invalid domains fail closed at construction time (API/domain boundary)
# ---------------------------------------------------------------------------


class TestInvalidDomainsFailClosedAtConstruction:
    def test_interval_correction_low_greater_than_high_is_rejected(self):
        with pytest.raises(ValidationError):
            IntervalCorrection(low=5.0, high=1.0)

    def test_relative_interval_correction_subtract_min_greater_than_max_is_rejected(self):
        with pytest.raises(ValidationError):
            RelativeIntervalCorrection(subtract_min=1.0, subtract_max=0.1)

    def test_interval_correction_nan_bounds_are_not_rejected_at_construction_but_fail_closed_at_evaluation(self):
        # NaN slips past low>high validation (nan > nan is False), so this is exactly
        # the "impossible correction domain" case that must fail closed downstream instead.
        correction = IntervalCorrection(low=float("nan"), high=float("nan"))
        rule = make_interval_rule()
        result = evaluate_materiality(rule, correction, 4.4)
        assert result.status != MaterialityStatus.IMMATERIAL
        assert result.status == MaterialityStatus.INDETERMINATE

    def test_empty_categorical_admissible_categories_is_a_legal_but_vacuous_domain(self):
        correction = CategoricalCorrection(admissible_categories=set())
        assert correction.admissible_categories == set()
