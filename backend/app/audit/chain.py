import hashlib
import json

from app.db.models import AuditLogORM

GENESIS_HASH = "0" * 64


def canonical_payload(entry: AuditLogORM) -> str:
    return json.dumps(
        {
            "seq": entry.seq,
            "occurred_at": entry.occurred_at.strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
            "actor_user_id": entry.actor_user_id,
            "actor_email": entry.actor_email,
            "action": entry.action,
            "target_type": entry.target_type,
            "target_id": entry.target_id,
            "outcome": entry.outcome,
            "ip": entry.ip,
            "details": entry.details,
            "prev_hash": entry.prev_hash,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def hash_entry(entry: AuditLogORM) -> str:
    return hashlib.sha256((entry.prev_hash + canonical_payload(entry)).encode()).hexdigest()
