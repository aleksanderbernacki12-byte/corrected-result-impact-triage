from datetime import datetime, timezone

from app.domain.corrections import RelativeIntervalCorrection
from app.domain.enums import MaterialityStatus
from app.domain.models import HistoricalCase, HistoricalRule, Incident
from app.domain.rules import IntervalBand, IntervalRule
from app.services import incident_service


def _incident(incident_id: str = "INC-K-001") -> Incident:
    return Incident(
        id=incident_id,
        name="Potassium calibration bias",
        analyte="K",
        instrument_id="ANALYZER-7",
        affected_start=datetime(2026, 1, 10, tzinfo=timezone.utc),
        affected_end=datetime(2026, 1, 12, tzinfo=timezone.utc),
        correction=RelativeIntervalCorrection(subtract_min=0.2, subtract_max=0.5),
    )


def _rule(rule_id: str = "RULE-K-V3") -> HistoricalRule:
    return HistoricalRule(
        id=rule_id,
        version="3",
        valid_from=datetime(2025, 1, 1, tzinfo=timezone.utc),
        definition=IntervalRule(
            field="potassium",
            bands=[
                IntervalBand(label="LOW", max=3.5, max_inclusive=False),
                IntervalBand(label="ROUTINE", min=3.5, min_inclusive=True, max=5.0, max_inclusive=True),
                IntervalBand(label="HIGH", min=5.0, min_inclusive=False, max=6.0, max_inclusive=False),
                IntervalBand(label="CRITICAL", min=6.0, min_inclusive=True),
            ],
        ),
    )


def _case(case_id: str = "P001") -> HistoricalCase:
    return HistoricalCase(
        id=case_id,
        incident_id="INC-K-001",
        patient_ref=f"SYN-{case_id}",
        timestamp=datetime(2026, 1, 10, 10, 10, tzinfo=timezone.utc),
        analyte="K",
        original_value=4.4,
        unit="mmol/L",
        instrument_id="ANALYZER-7",
        historical_rule_id="RULE-K-V3",
        historical_output="ROUTINE",
    )


# --- Incident CRUD --------------------------------------------------------

def test_create_and_get_incident_round_trips_the_correction(db_session):
    incident_service.create_incident(db_session, _incident())

    fetched = incident_service.get_incident(db_session, "INC-K-001")

    assert fetched is not None
    assert isinstance(fetched.correction, RelativeIntervalCorrection)
    assert fetched.correction.subtract_min == 0.2


def test_get_incident_returns_none_when_missing(db_session):
    assert incident_service.get_incident(db_session, "does-not-exist") is None


def test_list_incidents_returns_everything_created(db_session):
    incident_service.create_incident(db_session, _incident("INC-A"))
    incident_service.create_incident(db_session, _incident("INC-B"))

    ids = {incident.id for incident in incident_service.list_incidents(db_session)}

    assert ids == {"INC-A", "INC-B"}


# --- HistoricalRule CRUD ---------------------------------------------------

def test_create_and_get_rule_round_trips_the_definition(db_session):
    incident_service.create_rule(db_session, _rule())

    fetched = incident_service.get_rule(db_session, "RULE-K-V3")

    assert fetched is not None
    assert isinstance(fetched.definition, IntervalRule)
    assert fetched.definition.label_for(4.4) == "ROUTINE"


def test_list_rules_returns_everything_created(db_session):
    incident_service.create_rule(db_session, _rule("RULE-A"))
    incident_service.create_rule(db_session, _rule("RULE-B"))

    ids = {rule.id for rule in incident_service.list_rules(db_session)}

    assert ids == {"RULE-A", "RULE-B"}


# --- HistoricalCase storage -------------------------------------------------

def test_add_cases_and_list_cases_for_incident(db_session):
    incident_service.create_incident(db_session, _incident())
    incident_service.add_cases(db_session, [_case("P001"), _case("P002")])

    cases = incident_service.list_cases_for_incident(db_session, "INC-K-001")

    assert {case.id for case in cases} == {"P001", "P002"}


def test_get_case_returns_none_when_missing(db_session):
    assert incident_service.get_case(db_session, "does-not-exist") is None


# --- Bulk analysis orchestration (persists AnalysisResult rows) -----------

def test_run_incident_analysis_persists_one_result_per_case(db_session):
    incident_service.create_incident(db_session, _incident())
    incident_service.create_rule(db_session, _rule())
    incident_service.add_cases(db_session, [_case("P001")])

    results = incident_service.run_incident_analysis(db_session, "INC-K-001")

    assert len(results) == 1
    assert results[0].status == MaterialityStatus.IMMATERIAL  # domain stays ROUTINE at 4.4

    stored = incident_service.list_results_for_incident(db_session, "INC-K-001")
    assert len(stored) == 1
    assert stored[0].case_id == "P001"


def test_run_incident_analysis_twice_creates_a_new_result_version_without_deleting_the_old(db_session):
    incident_service.create_incident(db_session, _incident())
    incident_service.create_rule(db_session, _rule())
    incident_service.add_cases(db_session, [_case("P001")])

    first_run = incident_service.run_incident_analysis(db_session, "INC-K-001")
    second_run = incident_service.run_incident_analysis(db_session, "INC-K-001")

    assert first_run[0].id != second_run[0].id
    stored = incident_service.list_results_for_incident(db_session, "INC-K-001")
    assert len(stored) == 2
