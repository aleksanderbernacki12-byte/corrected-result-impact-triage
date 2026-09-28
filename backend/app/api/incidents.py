from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.auth.dependencies import Admin, Reviewer
from app.db.session import get_db
from app.domain.models import Incident
from app.services import incident_service

router = APIRouter(tags=["incidents"])


@router.post("/incidents", response_model=Incident, status_code=201)
def create_incident(incident: Incident, user: Admin, db: Session = Depends(get_db)) -> Incident:
    # Recorded before the service commits, so the row and the incident share a transaction.
    audit.record(db, user.actor, "incident.create", target_type="incident", target_id=incident.id)
    return incident_service.create_incident(db, incident)


@router.get("/incidents", response_model=list[Incident])
def list_incidents(user: Reviewer, db: Session = Depends(get_db)) -> list[Incident]:
    incidents = incident_service.list_incidents(db)
    audit.record(db, user.actor, "incident.list", details={"count": len(incidents)})
    db.commit()
    return incidents


@router.get("/incidents/{incident_id}", response_model=Incident)
def get_incident(incident_id: str, user: Reviewer, db: Session = Depends(get_db)) -> Incident:
    incident = incident_service.get_incident(db, incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found")
    audit.record(db, user.actor, "incident.view", target_type="incident", target_id=incident_id)
    db.commit()
    return incident
