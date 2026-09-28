import csv
import io
import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.audit.chain import GENESIS_HASH, hash_entry
from app.db.models import AuditLogORM


@dataclass(frozen=True)
class Actor:
    user_id: int | None
    email: str
    ip: str | None = None


CLI_ACTOR = Actor(user_id=None, email="cli")


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def record(
    db: Session,
    actor: Actor,
    action: str,
    *,
    target_type: str | None = None,
    target_id: str | None = None,
    outcome: str = "success",
    details: dict | None = None,
) -> AuditLogORM:
    """Adds an entry to the caller's transaction: it is committed or rolled
    back together with the change it describes."""
    head = db.scalars(select(AuditLogORM).order_by(AuditLogORM.seq.desc()).limit(1)).first()
    entry = AuditLogORM(
        seq=head.seq + 1 if head else 1,
        occurred_at=utcnow(),
        actor_user_id=actor.user_id,
        actor_email=actor.email,
        action=action,
        target_type=target_type,
        target_id=target_id,
        outcome=outcome,
        ip=actor.ip,
        details=details or {},
        prev_hash=head.hash if head else GENESIS_HASH,
    )
    entry.hash = hash_entry(entry)
    db.add(entry)
    db.flush()
    return entry


def record_failure(
    db: Session,
    actor: Actor,
    action: str,
    *,
    outcome: str,
    target_type: str | None = None,
    target_id: str | None = None,
    details: dict | None = None,
) -> None:
    """For denied or rejected requests: whatever the request did so far is
    rolled back, and the audit entry is committed on its own."""
    db.rollback()
    record(db, actor, action, target_type=target_type, target_id=target_id, outcome=outcome, details=details)
    db.commit()


@dataclass(frozen=True)
class ChainReport:
    checked: int
    head_seq: int | None
    head_hash: str | None
    problem: str | None = None
    problem_seq: int | None = None


def verify_chain(db: Session) -> ChainReport:
    expected_seq = 1
    prev_hash = GENESIS_HASH
    entries = db.scalars(select(AuditLogORM).order_by(AuditLogORM.seq).execution_options(yield_per=1000))
    for entry in entries:
        checked = expected_seq - 1
        head_seq = checked or None
        head_hash = prev_hash if checked else None
        if entry.seq != expected_seq:
            return ChainReport(
                checked, head_seq, head_hash, f"sequence gap: expected {expected_seq}, found {entry.seq}", entry.seq
            )
        if entry.prev_hash != prev_hash:
            return ChainReport(checked, head_seq, head_hash, "prev_hash does not match the previous entry", entry.seq)
        if hash_entry(entry) != entry.hash:
            return ChainReport(checked, head_seq, head_hash, "hash does not match the entry's contents", entry.seq)
        prev_hash = entry.hash
        expected_seq += 1
    checked = expected_seq - 1
    return ChainReport(checked=checked, head_seq=checked or None, head_hash=prev_hash if checked else None)


@dataclass(frozen=True)
class AuditFilters:
    actor_email: str | None = None
    action: str | None = None
    target_type: str | None = None
    target_id: str | None = None
    since: datetime | None = None
    until: datetime | None = None

    def as_details(self) -> dict:
        return {
            name: value.isoformat() if isinstance(value, datetime) else value
            for name, value in asdict(self).items()
            if value is not None
        }


def _naive_utc(value: datetime) -> datetime:
    return value.astimezone(UTC).replace(tzinfo=None) if value.tzinfo else value


def _filtered(filters: AuditFilters) -> Select:
    query = select(AuditLogORM)
    if filters.actor_email:
        query = query.where(AuditLogORM.actor_email == filters.actor_email.strip().lower())
    if filters.action:
        query = query.where(AuditLogORM.action == filters.action)
    if filters.target_type:
        query = query.where(AuditLogORM.target_type == filters.target_type)
    if filters.target_id:
        query = query.where(AuditLogORM.target_id == filters.target_id)
    if filters.since:
        query = query.where(AuditLogORM.occurred_at >= _naive_utc(filters.since))
    if filters.until:
        query = query.where(AuditLogORM.occurred_at < _naive_utc(filters.until))
    return query


def list_entries(db: Session, filters: AuditFilters, *, page: int, page_size: int) -> tuple[list[AuditLogORM], int]:
    total_count = db.scalar(select(func.count()).select_from(_filtered(filters).subquery())) or 0
    entries = db.scalars(
        _filtered(filters).order_by(AuditLogORM.seq.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return list(entries), total_count


def all_entries(db: Session, filters: AuditFilters) -> list[AuditLogORM]:
    return list(db.scalars(_filtered(filters).order_by(AuditLogORM.seq)))


CSV_COLUMNS = [
    "seq",
    "occurred_at",
    "actor_user_id",
    "actor_email",
    "action",
    "target_type",
    "target_id",
    "outcome",
    "ip",
    "details",
    "prev_hash",
    "hash",
]
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _spreadsheet_safe(value: object) -> str:
    text = "" if value is None else str(value)
    # Login emails and case ids reach this file unfiltered, and a spreadsheet
    # runs a cell that starts with one of these as a formula.
    return "'" + text if text.startswith(_FORMULA_PREFIXES) else text


def export_csv(entries: list[AuditLogORM]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(CSV_COLUMNS)
    for entry in entries:
        writer.writerow(
            [
                _spreadsheet_safe(value)
                for value in (
                    entry.seq,
                    entry.occurred_at.strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
                    entry.actor_user_id,
                    entry.actor_email,
                    entry.action,
                    entry.target_type,
                    entry.target_id,
                    entry.outcome,
                    entry.ip,
                    json.dumps(entry.details, sort_keys=True),
                    entry.prev_hash,
                    entry.hash,
                )
            ]
        )
    return buffer.getvalue()
