from sqlalchemy.orm import Session

from app.db.models import AnalysisResultORM, HistoricalCaseORM, HistoricalRuleORM, IncidentORM
from app.domain.models import AnalysisResult, HistoricalCase, HistoricalRule, Incident
from app.services.analysis_service import analyze_case, analyze_incident


# --- Incident --------------------------------------------------------------

def _incident_to_orm(incident: Incident) -> IncidentORM:
    return IncidentORM(
        id=incident.id,
        name=incident.name,
        description=incident.description,
        created_at=incident.created_at,
        status=incident.status,
        analyte=incident.analyte,
        instrument_id=incident.instrument_id,
        method_id=incident.method_id,
        affected_start=incident.affected_start,
        affected_end=incident.affected_end,
        correction=incident.correction.model_dump(mode="json"),
        source_document=incident.source_document,
        source_reference=incident.source_reference,
    )


def _incident_from_orm(orm: IncidentORM) -> Incident:
    return Incident(
        id=orm.id,
        name=orm.name,
        description=orm.description,
        created_at=orm.created_at,
        status=orm.status,
        analyte=orm.analyte,
        instrument_id=orm.instrument_id,
        method_id=orm.method_id,
        affected_start=orm.affected_start,
        affected_end=orm.affected_end,
        correction=orm.correction,
        source_document=orm.source_document,
        source_reference=orm.source_reference,
    )


def create_incident(db: Session, incident: Incident) -> Incident:
    orm = _incident_to_orm(incident)
    db.add(orm)
    db.commit()
    db.refresh(orm)
    return _incident_from_orm(orm)


def get_incident(db: Session, incident_id: str) -> Incident | None:
    orm = db.get(IncidentORM, incident_id)
    return _incident_from_orm(orm) if orm is not None else None


def list_incidents(db: Session) -> list[Incident]:
    return [_incident_from_orm(orm) for orm in db.query(IncidentORM).all()]


# --- HistoricalRule ----------------------------------------------------------

def _rule_to_orm(rule: HistoricalRule) -> HistoricalRuleORM:
    return HistoricalRuleORM(
        id=rule.id,
        version=rule.version,
        valid_from=rule.valid_from,
        valid_to=rule.valid_to,
        definition=rule.definition.model_dump(mode="json"),
        source=rule.source,
        unit=rule.unit,
    )


def _rule_from_orm(orm: HistoricalRuleORM) -> HistoricalRule:
    return HistoricalRule(
        id=orm.id,
        version=orm.version,
        valid_from=orm.valid_from,
        valid_to=orm.valid_to,
        definition=orm.definition,
        source=orm.source,
        unit=orm.unit,
    )


def create_rule(db: Session, rule: HistoricalRule) -> HistoricalRule:
    orm = _rule_to_orm(rule)
    db.add(orm)
    db.commit()
    db.refresh(orm)
    return _rule_from_orm(orm)


def get_rule(db: Session, rule_id: str) -> HistoricalRule | None:
    orm = db.get(HistoricalRuleORM, rule_id)
    return _rule_from_orm(orm) if orm is not None else None


def list_rules(db: Session) -> list[HistoricalRule]:
    return [_rule_from_orm(orm) for orm in db.query(HistoricalRuleORM).all()]


# --- HistoricalCase ----------------------------------------------------------

def _case_to_orm(case: HistoricalCase) -> HistoricalCaseORM:
    return HistoricalCaseORM(
        id=case.id,
        incident_id=case.incident_id,
        patient_ref=case.patient_ref,
        timestamp=case.timestamp,
        analyte=case.analyte,
        original_value=case.original_value,
        unit=case.unit,
        instrument_id=case.instrument_id,
        method_id=case.method_id,
        historical_rule_id=case.historical_rule_id,
        historical_output=case.historical_output,
    )


def _case_from_orm(orm: HistoricalCaseORM) -> HistoricalCase:
    return HistoricalCase(
        id=orm.id,
        incident_id=orm.incident_id,
        patient_ref=orm.patient_ref,
        timestamp=orm.timestamp,
        analyte=orm.analyte,
        original_value=orm.original_value,
        unit=orm.unit,
        instrument_id=orm.instrument_id,
        method_id=orm.method_id,
        historical_rule_id=orm.historical_rule_id,
        historical_output=orm.historical_output,
    )


def add_cases(db: Session, cases: list[HistoricalCase]) -> list[HistoricalCase]:
    orms = [_case_to_orm(case) for case in cases]
    db.add_all(orms)
    db.commit()
    for orm in orms:
        db.refresh(orm)
    return [_case_from_orm(orm) for orm in orms]


def get_case(db: Session, case_id: str) -> HistoricalCase | None:
    orm = db.get(HistoricalCaseORM, case_id)
    return _case_from_orm(orm) if orm is not None else None


def list_cases_for_incident(db: Session, incident_id: str) -> list[HistoricalCase]:
    orms = db.query(HistoricalCaseORM).filter(HistoricalCaseORM.incident_id == incident_id).all()
    return [_case_from_orm(orm) for orm in orms]


# --- AnalysisResult ----------------------------------------------------------

def _analysis_result_to_orm(result: AnalysisResult) -> AnalysisResultORM:
    return AnalysisResultORM(
        id=result.id,
        incident_id=result.incident_id,
        case_id=result.case_id,
        historical_rule_id=result.historical_rule_id,
        correction_hash=result.correction_hash,
        created_at=result.created_at,
        status=result.status.value,
        reason=result.reason,
        witness=result.witness,
        certificate=result.certificate,
        evaluator=result.evaluator,
        evaluator_version=result.evaluator_version,
    )


def _analysis_result_from_orm(orm: AnalysisResultORM) -> AnalysisResult:
    return AnalysisResult(
        id=orm.id,
        incident_id=orm.incident_id,
        case_id=orm.case_id,
        historical_rule_id=orm.historical_rule_id,
        correction_hash=orm.correction_hash,
        created_at=orm.created_at,
        status=orm.status,
        reason=orm.reason,
        witness=orm.witness,
        certificate=orm.certificate,
        evaluator=orm.evaluator,
        evaluator_version=orm.evaluator_version,
    )


def run_incident_analysis(db: Session, incident_id: str) -> list[AnalysisResult]:
    """Run bulk materiality analysis for every case in an incident and persist
    the results. Never overwrites a prior run: each call appends a fresh set
    of AnalysisResult rows (see PROJECT_CONTEXT.md section 12)."""
    incident = get_incident(db, incident_id)
    if incident is None:
        raise ValueError(f"Incident '{incident_id}' does not exist")

    cases = list_cases_for_incident(db, incident_id)
    rules = list_rules(db)
    results = analyze_incident(incident=incident, cases=cases, historical_rules=rules)

    orms = [_analysis_result_to_orm(result) for result in results]
    db.add_all(orms)
    db.commit()

    return results


def run_case_analysis(db: Session, case_id: str) -> AnalysisResult:
    case = get_case(db, case_id)
    if case is None:
        raise ValueError(f"Case '{case_id}' does not exist")

    incident = get_incident(db, case.incident_id)
    if incident is None:
        raise ValueError(f"Incident '{case.incident_id}' does not exist")

    rules = list_rules(db)
    result = analyze_case(case=case, incident=incident, historical_rules=rules)

    db.add(_analysis_result_to_orm(result))
    db.commit()

    return result


def list_results_for_incident(db: Session, incident_id: str, status: str | None = None) -> list[AnalysisResult]:
    query = db.query(AnalysisResultORM).filter(AnalysisResultORM.incident_id == incident_id)
    if status is not None:
        query = query.filter(AnalysisResultORM.status == status)
    return [_analysis_result_from_orm(orm) for orm in query.all()]


def results_for_case(db: Session, case_id: str) -> list[AnalysisResult]:
    orms = (
        db.query(AnalysisResultORM)
        .filter(AnalysisResultORM.case_id == case_id)
        .order_by(AnalysisResultORM.created_at.desc())
        .all()
    )
    return [_analysis_result_from_orm(orm) for orm in orms]


def latest_result_for_case(db: Session, case_id: str) -> AnalysisResult | None:
    orm = (
        db.query(AnalysisResultORM)
        .filter(AnalysisResultORM.case_id == case_id)
        .order_by(AnalysisResultORM.created_at.desc())
        .first()
    )
    return _analysis_result_from_orm(orm) if orm is not None else None


def get_result(db: Session, result_id: str) -> AnalysisResult | None:
    orm = db.get(AnalysisResultORM, result_id)
    return _analysis_result_from_orm(orm) if orm is not None else None


def list_cases_page(
    db: Session,
    incident_id: str,
    status: str | None = None,
    page: int = 1,
    page_size: int = 50,
) -> tuple[list[tuple[HistoricalCase, AnalysisResult | None]], int, int]:
    """Server-side paginated, server-side filtered, latest-result-per-case
    view of an incident's cases (Gate 31 section 1). Returns
    (page_items, total_count, filtered_count) - total_count is every case in
    the incident regardless of filter; filtered_count is how many match
    `status` (or equals total_count when status is None); page_items is
    bounded by page_size no matter how large the incident is.

    A case that has never been analyzed has no result and is only present
    in the unfiltered (status=None) view.
    """
    case_orms = db.query(HistoricalCaseORM).filter(HistoricalCaseORM.incident_id == incident_id).all()
    total_count = len(case_orms)

    result_orms = (
        db.query(AnalysisResultORM)
        .filter(AnalysisResultORM.incident_id == incident_id)
        .order_by(AnalysisResultORM.created_at.desc())
        .all()
    )
    latest_by_case_id: dict[str, AnalysisResultORM] = {}
    for orm in result_orms:
        latest_by_case_id.setdefault(orm.case_id, orm)  # first-seen wins: already ordered newest-first

    case_orms.sort(key=lambda c: c.id)

    if status is not None:
        filtered_orms = [c for c in case_orms if (r := latest_by_case_id.get(c.id)) is not None and r.status == status]
    else:
        filtered_orms = case_orms

    filtered_count = len(filtered_orms)
    start = (page - 1) * page_size
    page_slice = filtered_orms[start : start + page_size]

    items = [
        (
            _case_from_orm(case_orm),
            _analysis_result_from_orm(latest_by_case_id[case_orm.id]) if case_orm.id in latest_by_case_id else None,
        )
        for case_orm in page_slice
    ]
    return items, total_count, filtered_count
