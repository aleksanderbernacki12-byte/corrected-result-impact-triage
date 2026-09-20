from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domain.models import Incident
from app.services import incident_service

router = APIRouter(tags=["incidents"])


@router.post("/incidents", response_model=Incident, status_code=201)
def create_incident(incident: Incident, db: Session = Depends(get_db)) -> Incident:
    return incident_service.create_incident(db, incident)


@router.get("/incidents", response_model=list[Incident])
def list_incidents(db: Session = Depends(get_db)) -> list[Incident]:
    return incident_service.list_incidents(db)


@router.get("/incidents/{incident_id}", response_model=Incident)
def get_incident(incident_id: str, db: Session = Depends(get_db)) -> Incident:
    incident = incident_service.get_incident(db, incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found")
    return incident
