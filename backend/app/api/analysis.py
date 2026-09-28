from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.auth.dependencies import Reviewer
from app.db.session import get_db
from app.domain.enums import MaterialityStatus
from app.domain.models import AnalysisResult, EvidencePackage
from app.services import incident_service
from app.services.evidence_service import build_evidence_package, export_results_csv

router = APIRouter(tags=["analysis"])


@router.post("/incidents/{incident_id}/analyze", response_model=list[AnalysisResult])
def analyze_incident(incident_id: str, user: Reviewer, db: Session = Depends(get_db)) -> list[AnalysisResult]:
    if incident_service.get_incident(db, incident_id) is None:
        raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found")
    audit.record(db, user.actor, "analysis.run", target_type="incident", target_id=incident_id)
    return incident_service.run_incident_analysis(db, incident_id)


@router.post("/incidents/{incident_id}/cases/{case_id}/analyze", response_model=AnalysisResult)
def analyze_case(incident_id: str, case_id: str, user: Reviewer, db: Session = Depends(get_db)) -> AnalysisResult:
    if incident_service.get_case(db, incident_id, case_id) is None:
        raise HTTPException(status_code=404, detail=f"Case '{case_id}' not found in incident '{incident_id}'")
    audit.record(db, user.actor, "analysis.run", target_type="case", target_id=f"{incident_id}/{case_id}")
    return incident_service.run_case_analysis(db, incident_id, case_id)


@router.get("/incidents/{incident_id}/results", response_model=list[AnalysisResult])
def get_incident_results(
    incident_id: str, user: Reviewer, status: MaterialityStatus | None = None, db: Session = Depends(get_db)
) -> list[AnalysisResult]:
    if incident_service.get_incident(db, incident_id) is None:
        raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found")
    status_value = status.value if status is not None else None
    results = incident_service.list_results_for_incident(db, incident_id, status=status_value)
    audit.record(
        db,
        user.actor,
        "result.list",
        target_type="incident",
        target_id=incident_id,
        details={"status": status_value, "count": len(results)},
    )
    db.commit()
    return results


@router.get("/incidents/{incident_id}/results/export")
def export_incident_results(
    incident_id: str, user: Reviewer, status: MaterialityStatus | None = None, db: Session = Depends(get_db)
) -> Response:
    incident = incident_service.get_incident(db, incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found")
    status_value = status.value if status is not None else None
    rules_by_id = {rule.id: rule for rule in incident_service.list_rules(db)}
    entries = []
    for case, result in incident_service.list_latest_results_with_cases(db, incident_id, status=status_value):
        rule = rules_by_id.get(result.historical_rule_id) if result.historical_rule_id else None
        entries.append((result, case, build_evidence_package(result=result, case=case, incident=incident, rule=rule)))
    csv_text = export_results_csv(entries)
    audit.record(
        db,
        user.actor,
        "result.export",
        target_type="incident",
        target_id=incident_id,
        details={"status": status_value, "rows": len(entries)},
    )
    db.commit()
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{incident_id}_results.csv"'},
    )


@router.get("/incidents/{incident_id}/cases/{case_id}/result", response_model=AnalysisResult)
def get_case_result(incident_id: str, case_id: str, user: Reviewer, db: Session = Depends(get_db)) -> AnalysisResult:
    result = incident_service.latest_result_for_case(db, incident_id, case_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"No analysis result for case '{case_id}'")
    audit.record(db, user.actor, "result.view", target_type="case", target_id=f"{incident_id}/{case_id}")
    db.commit()
    return result


@router.get("/incidents/{incident_id}/cases/{case_id}/results", response_model=list[AnalysisResult])
def get_case_results(
    incident_id: str, case_id: str, user: Reviewer, db: Session = Depends(get_db)
) -> list[AnalysisResult]:
    results = incident_service.results_for_case(db, incident_id, case_id)
    audit.record(
        db,
        user.actor,
        "result.history",
        target_type="case",
        target_id=f"{incident_id}/{case_id}",
        details={"count": len(results)},
    )
    db.commit()
    return results


@router.get("/results/{result_id}/evidence", response_model=EvidencePackage)
def get_evidence(result_id: str, user: Reviewer, db: Session = Depends(get_db)) -> EvidencePackage:
    result = incident_service.get_result(db, result_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"Result '{result_id}' not found")

    case = incident_service.get_case(db, result.incident_id, result.case_id)
    incident = incident_service.get_incident(db, result.incident_id)
    rule = incident_service.get_rule(db, result.historical_rule_id) if result.historical_rule_id else None

    package = build_evidence_package(result=result, case=case, incident=incident, rule=rule)
    audit.record(db, user.actor, "evidence.view", target_type="result", target_id=result_id)
    db.commit()
    return package
