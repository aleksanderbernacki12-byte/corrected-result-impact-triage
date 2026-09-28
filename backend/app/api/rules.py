from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.auth.dependencies import Admin, Reviewer
from app.db.session import get_db
from app.domain.models import HistoricalRule
from app.services import incident_service

router = APIRouter(tags=["rules"])


@router.post("/rules", response_model=HistoricalRule, status_code=201)
def create_rule(rule: HistoricalRule, user: Admin, db: Session = Depends(get_db)) -> HistoricalRule:
    audit.record(db, user.actor, "rule.create", target_type="rule", target_id=rule.id)
    return incident_service.create_rule(db, rule)


@router.get("/rules", response_model=list[HistoricalRule])
def list_rules(user: Reviewer, db: Session = Depends(get_db)) -> list[HistoricalRule]:
    rules = incident_service.list_rules(db)
    audit.record(db, user.actor, "rule.list", details={"count": len(rules)})
    db.commit()
    return rules


@router.get("/rules/{rule_id}", response_model=HistoricalRule)
def get_rule(rule_id: str, user: Reviewer, db: Session = Depends(get_db)) -> HistoricalRule:
    rule = incident_service.get_rule(db, rule_id)
    if rule is None:
        raise HTTPException(status_code=404, detail=f"Rule '{rule_id}' not found")
    audit.record(db, user.actor, "rule.view", target_type="rule", target_id=rule_id)
    db.commit()
    return rule
