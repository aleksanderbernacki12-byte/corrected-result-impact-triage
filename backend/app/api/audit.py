from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.auth.dependencies import Admin
from app.db.session import get_db

router = APIRouter(prefix="/audit", tags=["audit"])


class AuditEntry(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    seq: int
    occurred_at: datetime
    actor_user_id: int | None
    actor_email: str
    action: str
    target_type: str | None
    target_id: str | None
    outcome: str
    ip: str | None
    details: dict
    prev_hash: str
    hash: str


class AuditPage(BaseModel):
    items: list[AuditEntry]
    page: int
    page_size: int
    total_count: int
    total_pages: int


def audit_filters(
    actor_email: str | None = None,
    action: str | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
) -> audit.AuditFilters:
    return audit.AuditFilters(
        actor_email=actor_email, action=action, target_type=target_type, target_id=target_id, since=since, until=until
    )


@router.get("", response_model=AuditPage)
def list_audit_entries(
    user: Admin,
    filters: audit.AuditFilters = Depends(audit_filters),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50),
    db: Session = Depends(get_db),
) -> AuditPage:
    if page_size not in (25, 50, 100):
        raise HTTPException(status_code=422, detail="page_size must be one of 25, 50, 100")
    entries, total_count = audit.list_entries(db, filters, page=page, page_size=page_size)
    # Built before the audit row is committed: commit expires the ORM objects.
    result = AuditPage(
        items=[AuditEntry.model_validate(entry) for entry in entries],
        page=page,
        page_size=page_size,
        total_count=total_count,
        total_pages=max(1, -(-total_count // page_size)),
    )
    audit.record(db, user.actor, "audit.view", details={"filters": filters.as_details(), "page": page})
    db.commit()
    return result


@router.get("/export")
def export_audit_entries(
    user: Admin, filters: audit.AuditFilters = Depends(audit_filters), db: Session = Depends(get_db)
) -> Response:
    entries = audit.all_entries(db, filters)
    csv_text = audit.export_csv(entries)
    audit.record(db, user.actor, "audit.export", details={"filters": filters.as_details(), "rows": len(entries)})
    db.commit()
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="audit_log.csv"'},
    )
