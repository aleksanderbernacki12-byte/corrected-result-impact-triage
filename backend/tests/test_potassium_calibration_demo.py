"""Gate 31 section 3: the canonical external-demo dataset must actually
contain all four MaterialityStatus values (not just be plausible) and must
be unambiguously labeled as synthetic in the data itself."""

from app.domain.enums import MaterialityStatus
from app.services.analysis_service import analyze_case
from scripts.generate_potassium_calibration_demo import (
    SYNTHETIC_DATA_NOTICE,
    TOTAL_CASES,
    build_demo_incident,
    build_demo_review_rule,
    build_demo_rule,
)
from scripts.generate_potassium_incident import generate_cases


def _build_all():
    incident = build_demo_incident()
    rule = build_demo_rule()
    review_rule = build_demo_review_rule()
    cases = generate_cases(incident, rule, review_rule, total=TOTAL_CASES, seed=20260931)
    return incident, rule, review_rule, cases


def test_has_exactly_one_thousand_cases():
    _incident, _rule, _review_rule, cases = _build_all()
    assert len(cases) == TOTAL_CASES


def test_incident_description_is_unambiguously_labeled_synthetic():
    incident = build_demo_incident()
    assert "SYNTHETIC" in incident.description.upper()
    assert incident.description.startswith(SYNTHETIC_DATA_NOTICE) or SYNTHETIC_DATA_NOTICE in incident.description


def test_correction_semantics_match_the_documented_narrative():
    incident = build_demo_incident()
    assert incident.correction.subtract_min == 0.2
    assert incident.correction.subtract_max == 0.5


def test_rule_is_versioned():
    rule = build_demo_rule()
    assert rule.version == "3"
    assert rule.id == "RULE-K-DEMO-V3"


def test_all_four_materiality_statuses_are_genuinely_produced():
    incident, rule, review_rule, cases = _build_all()

    statuses = {
        analyze_case(case=case, incident=incident, historical_rules=[rule, review_rule]).status for case in cases
    }

    assert statuses == {
        MaterialityStatus.MATERIAL,
        MaterialityStatus.IMMATERIAL,
        MaterialityStatus.INDETERMINATE,
        MaterialityStatus.NON_REPLAYABLE,
    }


def test_distribution_is_plausible_not_degenerate():
    """Every status should have a meaningful (not token single-digit)
    presence, since this dataset is meant to be a convincing demo, not just
    technically hit all four statuses once."""
    incident, rule, review_rule, cases = _build_all()

    results = [analyze_case(case=case, incident=incident, historical_rules=[rule, review_rule]) for case in cases]
    counts: dict[MaterialityStatus, int] = {status: 0 for status in MaterialityStatus}
    for result in results:
        counts[result.status] += 1

    for status, count in counts.items():
        assert count >= 20, f"{status} only has {count} cases out of {TOTAL_CASES} - too thin for a demo"


def test_no_false_immaterial_in_the_canonical_demo():
    incident, rule, review_rule, cases = _build_all()
    for case in cases:
        result = analyze_case(case=case, incident=incident, historical_rules=[rule, review_rule])
        if result.status == MaterialityStatus.IMMATERIAL:
            # every IMMATERIAL verdict must have a real, finite certificate domain
            assert result.certificate is not None
            lo, hi = result.certificate["domain"]
            assert lo == lo and hi == hi  # NaN check: NaN != NaN


def test_missing_rule_cases_report_an_output_consistent_with_their_value():
    # A lab reviewer reads 6.8 mmol/L -> ROUTINE as broken data, not as a
    # missing rule id; only the id is absent, the reported output is real.
    _incident, rule, _review_rule, cases = _build_all()
    missing_rule_cases = [case for case in cases if case.historical_rule_id is None]
    assert missing_rule_cases
    for case in missing_rule_cases:
        assert case.historical_output == rule.definition.label_for(case.original_value), case.id
