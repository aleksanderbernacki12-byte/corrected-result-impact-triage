from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domain.models import HistoricalCase
from app.services import incident_service
from app.services.import_service import parse_cases_csv

router = APIRouter(tags=["cases"])


@router.post("/incidents/{incident_id}/cases/import", response_model=list[HistoricalCase], status_code=201)
def import_cases(incident_id: str, file: UploadFile = File(...), db: Session = Depends(get_db)) -> list[HistoricalCase]:
    if incident_service.get_incident(db, incident_id) is None:
        raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found")

    cases = parse_cases_csv(file.file, incident_id=incident_id)
    return incident_service.add_cases(db, cases)


@router.get("/incidents/{incident_id}/cases", response_model=list[HistoricalCase])
def list_cases(incident_id: str, db: Session = Depends(get_db)) -> list[HistoricalCase]:
    if incident_service.get_incident(db, incident_id) is None:
        raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found")
    return incident_service.list_cases_for_incident(db, incident_id)


@router.get("/cases/{case_id}", response_model=HistoricalCase)
def get_case(case_id: str, db: Session = Depends(get_db)) -> HistoricalCase:
    case = incident_service.get_case(db, case_id)
    if case is None:
        raise HTTPException(status_code=404, detail=f"Case '{case_id}' not found")
    return case
