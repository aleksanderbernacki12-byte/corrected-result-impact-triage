from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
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
