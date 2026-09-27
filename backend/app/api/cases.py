from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domain.enums import MaterialityStatus
from app.domain.models import CaseListPage, CaseListPageItem, HistoricalCase
from app.services import incident_service
from app.services.import_service import CaseImportError, parse_cases_csv

router = APIRouter(tags=["cases"])


@router.post("/incidents/{incident_id}/cases/import", response_model=list[HistoricalCase], status_code=201)
def import_cases(
    incident_id: str,
    file: UploadFile = File(...),
    timezone: str | None = Query(
        default=None,
        description="IANA zone (e.g. Europe/Stockholm) for timestamps that carry no UTC offset; without it they are rejected",
    ),
    db: Session = Depends(get_db),
) -> list[HistoricalCase]:
    incident = incident_service.get_incident(db, incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found")

    naive_timezone = None
    if timezone is not None:
        try:
            naive_timezone = ZoneInfo(timezone)
        except (ZoneInfoNotFoundError, ValueError):
            raise HTTPException(status_code=422, detail={"errors": [f"Unknown timezone '{timezone}'"]})

    try:
        cases = parse_cases_csv(file.file.read(), incident=incident, naive_timezone=naive_timezone)
    except CaseImportError as error:
        raise HTTPException(status_code=422, detail={"errors": error.errors})

    existing = incident_service.find_existing_case_ids(db, incident_id, [case.id for case in cases])
    if existing:
        raise HTTPException(
            status_code=409,
            detail={"errors": [f"case_id '{case_id}' already exists in this incident" for case_id in existing]},
        )
    return incident_service.add_cases(db, cases)


@router.get("/incidents/{incident_id}/cases", response_model=list[HistoricalCase])
def list_cases(incident_id: str, db: Session = Depends(get_db)) -> list[HistoricalCase]:
    if incident_service.get_incident(db, incident_id) is None:
        raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found")
    return incident_service.list_cases_for_incident(db, incident_id)


@router.get("/incidents/{incident_id}/cases/page", response_model=CaseListPage)
def get_cases_page(
    incident_id: str,
    status: MaterialityStatus | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50),
    db: Session = Depends(get_db),
) -> CaseListPage:
    """Server-side paginated, server-side filtered, latest-result-per-case
    Case List (Gate 31 section 1). Never fetches or renders the full case
    population just to display one page."""
    if page_size not in (25, 50, 100):
        raise HTTPException(status_code=422, detail="page_size must be one of 25, 50, 100")
    if incident_service.get_incident(db, incident_id) is None:
        raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found")

    status_value = status.value if status is not None else None
    items, total_count, filtered_count = incident_service.list_cases_page(
        db, incident_id, status=status_value, page=page, page_size=page_size
    )
    total_pages = max(1, -(-filtered_count // page_size))  # ceil division

    return CaseListPage(
        items=[CaseListPageItem(case=case, result=result) for case, result in items],
        page=page,
        page_size=page_size,
        total_count=total_count,
        filtered_count=filtered_count,
        total_pages=total_pages,
    )


# Declared after /cases/page, so a lab case_id of literally "page" is only
# reachable through the case list, not this route.
@router.get("/incidents/{incident_id}/cases/{case_id}", response_model=HistoricalCase)
def get_case(incident_id: str, case_id: str, db: Session = Depends(get_db)) -> HistoricalCase:
    case = incident_service.get_case(db, incident_id, case_id)
    if case is None:
        raise HTTPException(status_code=404, detail=f"Case '{case_id}' not found in incident '{incident_id}'")
    return case
