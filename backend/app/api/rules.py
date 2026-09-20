from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domain.models import HistoricalRule
from app.services import incident_service

router = APIRouter(tags=["rules"])


@router.post("/rules", response_model=HistoricalRule, status_code=201)
def create_rule(rule: HistoricalRule, db: Session = Depends(get_db)) -> HistoricalRule:
    return incident_service.create_rule(db, rule)


@router.get("/rules", response_model=list[HistoricalRule])
def list_rules(db: Session = Depends(get_db)) -> list[HistoricalRule]:
    return incident_service.list_rules(db)


@router.get("/rules/{rule_id}", response_model=HistoricalRule)
def get_rule(rule_id: str, db: Session = Depends(get_db)) -> HistoricalRule:
    rule = incident_service.get_rule(db, rule_id)
    if rule is None:
        raise HTTPException(status_code=404, detail=f"Rule '{rule_id}' not found")
    return rule
