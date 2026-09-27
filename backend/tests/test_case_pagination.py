"""Gate 31 section 1: server-side pagination for the Case List. The old
defect (Gate 30 section 1.6) was fetching every case + every historical
AnalysisResult for an incident just to display one page. These tests drive
incident_service.list_cases_page(), which must do the latest-per-case
dedup and status filtering server-side and only return one page's worth of
rows - while still reporting correct total/filtered counts for pagination
controls and status tabs.
"""

from datetime import datetime, timezone

from app.domain.corrections import RelativeIntervalCorrection
from app.domain.enums import MaterialityStatus
from app.domain.models import HistoricalCase, HistoricalRule, Incident
from app.domain.rules import IntervalBand, IntervalRule
from app.services import incident_service


def _incident(incident_id: str = "INC-PAGE") -> Incident:
    return Incident(
        id=incident_id,
        name="Pagination test incident",
        analyte="K",
        instrument_id="ANALYZER-7",
        affected_start=datetime(2026, 1, 10, tzinfo=timezone.utc),
        affected_end=datetime(2026, 1, 12, tzinfo=timezone.utc),
        correction=RelativeIntervalCorrection(subtract_min=0.2, subtract_max=0.5),
    )


def _rule() -> HistoricalRule:
    return HistoricalRule(
        id="RULE-PAGE",
        version="1",
        valid_from=datetime(2025, 1, 1, tzinfo=timezone.utc),
        unit="mmol/L",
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


def _case(index: int, incident_id: str, original_value: float, historical_output: str) -> HistoricalCase:
    return HistoricalCase(
        id=f"P{index:04d}",
        incident_id=incident_id,
        patient_ref=f"P{index:04d}",
        timestamp=datetime(2026, 1, 10, 10, 0, tzinfo=timezone.utc),
        analyte="K",
        original_value=original_value,
        unit="mmol/L",
        instrument_id="ANALYZER-7",
        historical_rule_id="RULE-PAGE",
        historical_output=historical_output,
    )


def _seed(db_session, total: int = 120) -> Incident:
    incident = _incident()
    incident_service.create_incident(db_session, incident)
    incident_service.create_rule(db_session, _rule())
    rule = _rule()
    cases = [_case(i, incident.id, 4.4, rule.definition.label_for(4.4)) for i in range(total)]
    incident_service.add_cases(db_session, cases)
    incident_service.run_incident_analysis(db_session, incident.id)
    return incident


class TestPaginationBasics:
    def test_default_page_size_is_50(self, db_session):
        incident = _seed(db_session, total=120)

        items, total_count, filtered_count = incident_service.list_cases_page(db_session, incident.id)

        assert len(items) == 50
        assert total_count == 120
        assert filtered_count == 120

    def test_page_2_returns_the_next_slice_not_a_repeat(self, db_session):
        incident = _seed(db_session, total=120)

        page1, _, _ = incident_service.list_cases_page(db_session, incident.id, page=1, page_size=50)
        page2, _, _ = incident_service.list_cases_page(db_session, incident.id, page=2, page_size=50)

        page1_ids = {case.id for case, _result in page1}
        page2_ids = {case.id for case, _result in page2}
        assert page1_ids.isdisjoint(page2_ids)
        assert len(page2) == 50

    def test_last_partial_page_returns_the_remainder(self, db_session):
        incident = _seed(db_session, total=120)

        page3, total_count, filtered_count = incident_service.list_cases_page(db_session, incident.id, page=3, page_size=50)

        assert len(page3) == 20  # 120 - 50 - 50
        assert total_count == 120
        assert filtered_count == 120

    def test_page_past_the_end_returns_empty_not_an_error(self, db_session):
        incident = _seed(db_session, total=10)

        items, total_count, filtered_count = incident_service.list_cases_page(db_session, incident.id, page=99, page_size=50)

        assert items == []
        assert total_count == 10
        assert filtered_count == 10

    def test_never_touches_more_than_page_size_case_rows_returned(self, db_session):
        # the point of pagination: no matter how large the incident, one
        # page response is bounded by page_size, not by the incident size.
        incident = _seed(db_session, total=500)

        items, total_count, filtered_count = incident_service.list_cases_page(db_session, incident.id, page=1, page_size=25)

        assert len(items) == 25
        assert total_count == 500


class TestPaginationFiltering:
    def test_status_filter_is_applied_before_pagination(self, db_session):
        incident = _incident()
        incident_service.create_incident(db_session, incident)
        incident_service.create_rule(db_session, _rule())
        rule = _rule()
        # 30 cases that land HIGH after correction (material), 90 that stay ROUTINE (immaterial)
        cases = []
        for i in range(30):
            cases.append(_case(i, incident.id, 5.3, rule.definition.label_for(5.3)))
        for i in range(30, 120):
            cases.append(_case(i, incident.id, 4.4, rule.definition.label_for(4.4)))
        incident_service.add_cases(db_session, cases)
        incident_service.run_incident_analysis(db_session, incident.id)

        items, total_count, filtered_count = incident_service.list_cases_page(
            db_session, incident.id, status=MaterialityStatus.MATERIAL.value, page=1, page_size=50
        )

        assert total_count == 120
        assert filtered_count == 30
        assert len(items) == 30
        assert all(result is not None and result.status == MaterialityStatus.MATERIAL for _case, result in items)

    def test_filtered_count_differs_from_total_count_and_paginates_correctly(self, db_session):
        incident = _incident()
        incident_service.create_incident(db_session, incident)
        incident_service.create_rule(db_session, _rule())
        rule = _rule()
        cases = [_case(i, incident.id, 5.3, rule.definition.label_for(5.3)) for i in range(70)]  # all MATERIAL after correction
        cases += [_case(i, incident.id, 4.4, rule.definition.label_for(4.4)) for i in range(70, 100)]  # all IMMATERIAL
        incident_service.add_cases(db_session, cases)
        incident_service.run_incident_analysis(db_session, incident.id)

        page1, total_count, filtered_count = incident_service.list_cases_page(
            db_session, incident.id, status=MaterialityStatus.MATERIAL.value, page=1, page_size=50
        )
        page2, _, _ = incident_service.list_cases_page(
            db_session, incident.id, status=MaterialityStatus.MATERIAL.value, page=2, page_size=50
        )

        assert total_count == 100
        assert filtered_count == 70
        assert len(page1) == 50
        assert len(page2) == 20


class TestPaginationDedupesToLatestResult:
    def test_rerunning_analysis_does_not_duplicate_rows_or_change_total_count(self, db_session):
        incident = _seed(db_session, total=60)

        incident_service.run_incident_analysis(db_session, incident.id)  # second run - more history, same cases

        items, total_count, filtered_count = incident_service.list_cases_page(db_session, incident.id, page=1, page_size=50)

        assert total_count == 60
        assert filtered_count == 60
        page_case_ids = [case.id for case, _result in items]
        assert len(page_case_ids) == len(set(page_case_ids))  # no duplicate rows despite 2x AnalysisResult rows

    def test_each_row_carries_the_newest_result_not_an_older_one(self, db_session):
        incident = _incident()
        incident_service.create_incident(db_session, incident)
        incident_service.create_rule(db_session, _rule())
        rule = _rule()
        case = _case(0, incident.id, 4.4, rule.definition.label_for(4.4))
        incident_service.add_cases(db_session, [case])

        first_result = incident_service.run_case_analysis(db_session, case.incident_id, case.id)
        # simulate the correction being revised: same case, different (fresh) analysis result
        import time

        time.sleep(0.001)
        second_result = incident_service.run_case_analysis(db_session, case.incident_id, case.id)

        items, _, _ = incident_service.list_cases_page(db_session, incident.id, page=1, page_size=50)
        assert len(items) == 1
        _case_row, result = items[0]
        assert result is not None
        assert result.id == second_result.id
        assert result.id != first_result.id


class TestPaginationHandlesNeverAnalyzedCases:
    def test_case_with_no_result_yet_appears_with_null_result_in_the_all_view(self, db_session):
        incident = _incident()
        incident_service.create_incident(db_session, incident)
        case = _case(0, incident.id, 4.4, "ROUTINE")
        incident_service.add_cases(db_session, [case])
        # deliberately never call run_incident_analysis / run_case_analysis

        items, total_count, filtered_count = incident_service.list_cases_page(db_session, incident.id, page=1, page_size=50)

        assert total_count == 1
        assert filtered_count == 1
        assert len(items) == 1
        _case_row, result = items[0]
        assert result is None

    def test_never_analyzed_cases_are_excluded_from_a_status_filter(self, db_session):
        incident = _incident()
        incident_service.create_incident(db_session, incident)
        case = _case(0, incident.id, 4.4, "ROUTINE")
        incident_service.add_cases(db_session, [case])

        items, total_count, filtered_count = incident_service.list_cases_page(
            db_session, incident.id, status=MaterialityStatus.MATERIAL.value, page=1, page_size=50
        )

        assert total_count == 1
        assert filtered_count == 0
        assert items == []
