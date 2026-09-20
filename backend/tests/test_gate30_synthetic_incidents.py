"""Gate 30 section 3: verifies the six additional synthetic incidents each
have >=100 cases and actually exercise the scenario they claim to, by
running every case through the real analyze_case() pipeline."""

from app.domain.enums import MaterialityStatus
from app.services.analysis_service import analyze_case
from scripts.generate_gate30_incidents import build_all


def _statuses(incident, rules, cases):
    return [analyze_case(case=case, incident=incident, historical_rules=rules).status for case in cases]


class TestSyntheticIncidentsHaveEnoughCases:
    def test_every_incident_has_at_least_100_cases(self):
        for key, (incident, rules, cases) in build_all().items():
            assert len(cases) >= 100, f"incident {key} ({incident.id}) has only {len(cases)} cases"


class TestIncidentAPositiveBias:
    def test_produces_a_genuine_mix_of_material_and_immaterial_no_false_immaterial(self):
        incident, rules, cases = build_all()["A"]
        statuses = _statuses(incident, rules, cases)
        assert MaterialityStatus.MATERIAL in statuses
        assert MaterialityStatus.IMMATERIAL in statuses
        assert MaterialityStatus.NON_REPLAYABLE not in statuses
        assert MaterialityStatus.INDETERMINATE not in statuses


class TestIncidentBNegativeBias:
    def test_produces_a_genuine_mix_of_material_and_immaterial(self):
        incident, rules, cases = build_all()["B"]
        statuses = _statuses(incident, rules, cases)
        assert MaterialityStatus.MATERIAL in statuses
        assert MaterialityStatus.IMMATERIAL in statuses
        assert MaterialityStatus.NON_REPLAYABLE not in statuses
        assert MaterialityStatus.INDETERMINATE not in statuses

    def test_correction_domain_moves_upward_from_original(self):
        # negative bias -> true value is HIGHER than reported
        incident, rules, cases = build_all()["B"]
        lo, hi = incident.correction.resolve_domain(4.0)
        assert lo > 4.0 and hi > 4.0


class TestIncidentCExactValue:
    def test_produces_a_genuine_mix_of_material_and_immaterial(self):
        incident, rules, cases = build_all()["C"]
        statuses = _statuses(incident, rules, cases)
        assert MaterialityStatus.MATERIAL in statuses
        assert MaterialityStatus.IMMATERIAL in statuses

    def test_every_material_witness_is_exactly_the_certified_value(self):
        incident, rules, cases = build_all()["C"]
        for case in cases:
            result = analyze_case(case=case, incident=incident, historical_rules=rules)
            if result.status == MaterialityStatus.MATERIAL:
                assert result.witness["potassium"] == 4.0


class TestIncidentDRuleVersionChange:
    def test_cases_correctly_tagged_with_their_own_window_are_evaluated_not_non_replayable(self):
        incident, rules, cases = build_all()["D"]
        # the deliberately mislabeled cases are a small, known minority; the
        # vast majority must evaluate normally under the correct rule version
        results = [analyze_case(case=case, incident=incident, historical_rules=rules) for case in cases]
        normal = [r for r in results if r.status in (MaterialityStatus.MATERIAL, MaterialityStatus.IMMATERIAL)]
        assert len(normal) >= len(cases) - 10

    def test_deliberately_mislabeled_version_cases_are_non_replayable_not_silently_applied(self):
        incident, rules, cases = build_all()["D"]
        results = {
            case.id: analyze_case(case=case, incident=incident, historical_rules=rules).status for case in cases
        }
        rule_v1, rule_v2 = rules
        mislabeled = [
            case
            for case in cases
            if (case.historical_rule_id == rule_v1.id and case.timestamp >= rule_v1.valid_to)
            or (case.historical_rule_id == rule_v2.id and case.timestamp < rule_v2.valid_from)
        ]
        assert len(mislabeled) > 0, "generator invariant broken: expected some deliberately mislabeled cases"
        for case in mislabeled:
            assert results[case.id] == MaterialityStatus.NON_REPLAYABLE

    def test_no_false_immaterial_anywhere_in_the_incident(self):
        incident, rules, cases = build_all()["D"]
        # this is the actual Gate 30 check: whatever else happens, mislabeled
        # or not, IMMATERIAL must only ever be emitted when it's genuinely true
        for case in cases:
            result = analyze_case(case=case, incident=incident, historical_rules=rules)
            if result.status == MaterialityStatus.IMMATERIAL:
                correct_rule = next(r for r in rules if r.valid_from <= case.timestamp and (r.valid_to is None or case.timestamp < r.valid_to))
                assert case.historical_rule_id == correct_rule.id, (
                    f"case {case.id} was classified IMMATERIAL using the wrong rule version"
                )


class TestIncidentEMissingRule:
    def test_every_case_is_non_replayable(self):
        incident, rules, cases = build_all()["E"]
        statuses = _statuses(incident, rules, cases)
        assert all(status == MaterialityStatus.NON_REPLAYABLE for status in statuses)

    def test_never_falls_back_to_the_one_available_rule(self):
        """The registry has exactly one rule (RULE-GATE30-E) that no case
        references. If _resolve_rule ever fell back to "the only rule
        available" instead of strictly matching historical_rule_id, this
        would silently produce MATERIAL/IMMATERIAL instead of NON_REPLAYABLE."""
        incident, rules, cases = build_all()["E"]
        assert len(rules) == 1
        assert all(case.historical_rule_id != rules[0].id for case in cases)
        statuses = _statuses(incident, rules, cases)
        assert MaterialityStatus.MATERIAL not in statuses
        assert MaterialityStatus.IMMATERIAL not in statuses


class TestIncidentFUnsupportedSemantics:
    def test_every_case_is_indeterminate_never_immaterial(self):
        incident, rules, cases = build_all()["F"]
        statuses = _statuses(incident, rules, cases)
        assert all(status == MaterialityStatus.INDETERMINATE for status in statuses)
        assert MaterialityStatus.IMMATERIAL not in statuses
