# Authentication and Audit Log Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every API request is tied to a signed-in person with a role (email + password + mandatory TOTP), and every security event, change and read of data lands in an append-only, hash-chained audit log.

**Architecture:** FastAPI owns users, sessions, authorization and auditing. Sessions are database rows looked up by the SHA-256 of an opaque bearer token. Next.js keeps that token in an httpOnly cookie and forwards it from its server-side calls. Audit rows are written in the same transaction as the change they record, and SQLite transactions start with `BEGIN IMMEDIATE`, so the chain cannot fork. Alembic replaces `create_all()`.

**Tech Stack:** FastAPI, SQLAlchemy 2, SQLite, Alembic, argon2-cffi, pyotp, cryptography (Fernet), pytest; Next.js 16 App Router (server components, server actions, `proxy.ts`), `qrcode`.

**Spec:** [docs/superpowers/specs/2026-09-28-auth-audit-design.md](../specs/2026-09-28-auth-audit-design.md)

---

## Conventions for every task

- Backend commands run from `backend/` with the existing virtualenv: `.venv/bin/python -m pytest -q`.
- Frontend commands run from `frontend/`. Read `frontend/AGENTS.md` first: this Next.js version differs from older ones, and its docs are in `node_modules/next/dist/docs/`.
- Before the first change: `git status` and `git log --oneline -5` in the repo root. Stop and ask if there are commits or changes you do not recognise (repo `CLAUDE.md`).
- Commit messages are in English, short, and say why. End each with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Stage files by name, never `git add -A`.
- The suite must be green at the end of every task. The suite had 222 tests before this plan.
- Datetimes in the database are naive UTC, as in the rest of the app.
- Comments only where the reason is not obvious, matching the existing code.

## File structure

Backend, new:
- `backend/alembic.ini`: Alembic config; `script_location` points at `migrations/`.
- `backend/migrations/env.py`, `script.py.mako`, `versions/0001_baseline.py`, `versions/0002_audit_log.py`, `versions/0003_users_sessions.py`.
- `backend/app/db/migrate.py`: `migrate(url)`: stamps a pre-migration database, then upgrades to head. The container runs it on start.
- `backend/app/audit/chain.py`: pure hashing of one audit entry.
- `backend/app/audit/service.py`: `Actor`, `record`, `record_failure`, `verify_chain`, filtered queries, CSV export.
- `backend/app/auth/roles.py`: `Role` and `has_role`.
- `backend/app/auth/passwords.py`: Argon2id hashing and the password rule.
- `backend/app/auth/totp.py`: Fernet-encrypted secrets and TOTP step matching.
- `backend/app/auth/service.py`: users, sessions, login, second factor, password change, admin operations.
- `backend/app/auth/dependencies.py`: `AuthContext`, `current_session`, `require_user`, `Reviewer`, `Admin`, `deny`, `client_ip`.
- `backend/app/api/auth.py`: `/api/auth/*`.
- `backend/app/api/audit.py`: `/api/audit`, `/api/audit/export`.
- `backend/app/cli.py`: `python -m app.cli …`.
- `backend/scripts/auth_helper.py`: `create_signed_in_user(db, email, role)` for scale scripts and tests.
- Tests: `tests/test_migrations.py`, `tests/test_audit_chain.py`, `tests/test_auth_service.py`, `tests/test_cli.py`, `tests/auth_helpers.py`, `tests/api/route_inventory.py`, `tests/api/test_auth_api.py`, `tests/api/test_route_protection.py`, `tests/api/test_route_audit.py`, `tests/api/test_audit_api.py`.

Backend, modified: `app/db/session.py`, `app/db/models.py`, `app/main.py`, `app/api/{incidents,rules,cases,analysis}.py`, `requirements.txt`, `Dockerfile`, `tests/conftest.py`, `tests/api/conftest.py`, `scripts/gate30_scale_test.py`, `scripts/gate31_scale_test.py`.

Frontend, new: `lib/sessionCookie.ts`, `lib/session.ts`, `lib/auth-api.ts`, `proxy.ts`, `app/login/actions.ts`, `app/login/page.tsx`, `app/login/mfa/page.tsx`, `app/login/password/page.tsx`, `components/LoginForm.tsx`, `components/CodeForm.tsx`, `components/PasswordChangeForm.tsx`, `app/audit/page.tsx`, `app/audit/export/route.ts`.

Frontend, modified: `lib/api.ts`, `lib/types.ts`, `lib/utils.ts`, `components/CaseImportForm.tsx`, `app/layout.tsx`, `app/incidents/[incidentId]/page.tsx`, `app/incidents/[incidentId]/import/page.tsx`, `app/incidents/[incidentId]/results/export/route.ts`, `package.json`.

Repo, modified: `scripts/seed_demo_incident.py`, `docker-compose.yml`, `.gitignore`, `README.md`, `docs/DEMO_WALKTHROUGH.md`. New: `docs/GATE_34_REPORT.md`.

---

### Task 1: Alembic baseline and the migrate entry point

**Files:**
- Create: `backend/alembic.ini`, `backend/migrations/env.py`, `backend/migrations/script.py.mako`, `backend/migrations/versions/0001_baseline.py`, `backend/app/db/migrate.py`
- Modify: `backend/app/main.py`, `backend/requirements.txt`, `backend/Dockerfile`
- Test: `backend/tests/test_migrations.py`

- [ ] **Step 1: Install Alembic and pin it**

```bash
cd backend
.venv/bin/pip install alembic
.venv/bin/pip freeze | grep -iE '^(alembic|mako|markupsafe)=='
```

Append the three printed `name==version` lines to `backend/requirements.txt`.

- [ ] **Step 2: Write the failing tests**

`backend/tests/test_migrations.py`:

```python
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text

from app.db import models as _models  # noqa: F401  (registers ORM tables on Base.metadata)
from app.db.migrate import alembic_config, migrate
from app.db.session import Base, make_engine

PRE_MIGRATION_TABLES = ("incidents", "historical_cases", "historical_rules", "analysis_results")


def _database_url(tmp_path, name: str) -> str:
    return f"sqlite:///{tmp_path / name}"


def test_upgrade_builds_every_model_table_on_an_empty_database(tmp_path):
    url = _database_url(tmp_path, "fresh.db")

    migrate(url)

    assert set(Base.metadata.tables) <= set(inspect(make_engine(url)).get_table_names())


def test_migrations_match_the_orm_models(tmp_path):
    url = _database_url(tmp_path, "check.db")
    migrate(url)

    # Raises AutoGenerateDiffsDetected if a model changed without a migration.
    command.check(alembic_config(url))


def test_a_database_built_by_create_all_is_stamped_and_keeps_its_rows(tmp_path):
    url = _database_url(tmp_path, "legacy.db")
    engine = make_engine(url)
    Base.metadata.create_all(engine, tables=[Base.metadata.tables[name] for name in PRE_MIGRATION_TABLES])
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO historical_rules (id, version, valid_from, definition) "
                "VALUES ('RULE-1', '1', '2026-01-01 00:00:00.000000', '{}')"
            )
        )

    migrate(url)

    head = ScriptDirectory.from_config(alembic_config(url)).get_current_head()
    with engine.connect() as connection:
        assert connection.execute(text("SELECT id FROM historical_rules")).scalar_one() == "RULE-1"
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == head
```

- [ ] **Step 3: Run them to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_migrations.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.db.migrate'`.

- [ ] **Step 4: Add the Alembic config**

`backend/alembic.ini`:

```ini
[alembic]
script_location = %(here)s/migrations
prepend_sys_path = .
```

`backend/migrations/env.py`:

```python
from alembic import context

from app.db import models as _models  # noqa: F401  (registers ORM tables on Base.metadata)
from app.db.session import DATABASE_URL, Base, make_engine

url = context.config.get_main_option("sqlalchemy.url") or DATABASE_URL

with make_engine(url).connect() as connection:
    # Batch mode: SQLite cannot ALTER most things in place.
    context.configure(connection=connection, target_metadata=Base.metadata, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()
```

`backend/migrations/script.py.mako`:

```mako
"""${message}"""

import sqlalchemy as sa
from alembic import op

revision = ${repr(up_revision)}
down_revision = ${repr(down_revision)}
branch_labels = ${repr(branch_labels)}
depends_on = ${repr(depends_on)}


def upgrade() -> None:
    ${upgrades if upgrades else "pass"}


def downgrade() -> None:
    ${downgrades if downgrades else "pass"}
```

- [ ] **Step 5: Write the baseline migration**

`backend/migrations/versions/0001_baseline.py` (mirrors `app/db/models.py` as of `747a829`):

```python
"""The four tables create_all() built before migrations existed."""

import sqlalchemy as sa
from alembic import op

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "incidents",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("description", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("analyte", sa.String(), nullable=False),
        sa.Column("instrument_id", sa.String(), nullable=False),
        sa.Column("method_id", sa.String(), nullable=True),
        sa.Column("affected_start", sa.DateTime(), nullable=False),
        sa.Column("affected_end", sa.DateTime(), nullable=False),
        sa.Column("correction", sa.JSON(), nullable=False),
        sa.Column("source_document", sa.String(), nullable=True),
        sa.Column("source_reference", sa.String(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "historical_cases",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("incident_id", sa.String(), nullable=False),
        sa.Column("patient_ref", sa.String(), nullable=False),
        sa.Column("timestamp", sa.DateTime(), nullable=False),
        sa.Column("analyte", sa.String(), nullable=False),
        sa.Column("original_value", sa.Float(), nullable=False),
        sa.Column("unit", sa.String(), nullable=False),
        sa.Column("instrument_id", sa.String(), nullable=False),
        sa.Column("method_id", sa.String(), nullable=True),
        sa.Column("historical_rule_id", sa.String(), nullable=True),
        sa.Column("historical_output", sa.String(), nullable=False),
        sa.PrimaryKeyConstraint("id", "incident_id"),
    )
    op.create_index("ix_historical_cases_incident_id", "historical_cases", ["incident_id"])
    op.create_table(
        "historical_rules",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("version", sa.String(), nullable=False),
        sa.Column("valid_from", sa.DateTime(), nullable=False),
        sa.Column("valid_to", sa.DateTime(), nullable=True),
        sa.Column("definition", sa.JSON(), nullable=False),
        sa.Column("source", sa.String(), nullable=True),
        sa.Column("unit", sa.String(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "analysis_results",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("incident_id", sa.String(), nullable=False),
        sa.Column("case_id", sa.String(), nullable=False),
        sa.Column("historical_rule_id", sa.String(), nullable=True),
        sa.Column("correction_hash", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("reason", sa.String(), nullable=False),
        sa.Column("witness", sa.JSON(), nullable=True),
        sa.Column("certificate", sa.JSON(), nullable=True),
        sa.Column("evaluator", sa.String(), nullable=False),
        sa.Column("evaluator_version", sa.String(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_analysis_results_incident_id", "analysis_results", ["incident_id"])
    op.create_index("ix_analysis_results_case_id", "analysis_results", ["case_id"])
    op.create_index("ix_analysis_results_created_at", "analysis_results", ["created_at"])
    op.create_index("ix_analysis_results_status", "analysis_results", ["status"])


def downgrade() -> None:
    op.drop_table("analysis_results")
    op.drop_table("historical_rules")
    op.drop_table("historical_cases")
    op.drop_table("incidents")
```

- [ ] **Step 6: Write the migrate entry point**

`backend/app/db/migrate.py`:

```python
"""Brings a database to the latest schema. The container runs this before
starting the API:

    python -m app.db.migrate
"""

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from app.db.session import DATABASE_URL, make_engine

ALEMBIC_INI = Path(__file__).resolve().parents[2] / "alembic.ini"


def alembic_config(database_url: str) -> Config:
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("sqlalchemy.url", database_url)
    return config


def migrate(database_url: str) -> None:
    config = alembic_config(database_url)
    table_names = set(inspect(make_engine(database_url)).get_table_names())
    # Databases from before migrations (e.g. the Docker demo volume) already
    # have the baseline tables; upgrading them from nothing would fail.
    if "incidents" in table_names and "alembic_version" not in table_names:
        command.stamp(config, "0001_baseline")
    command.upgrade(config, "head")


if __name__ == "__main__":
    migrate(DATABASE_URL)
```

- [ ] **Step 7: Stop creating tables on startup**

Replace the whole of `backend/app/main.py` with:

```python
from fastapi import FastAPI

from app.api import analysis, cases, incidents, rules

app = FastAPI(title="Corrected Result Impact Triage")

app.include_router(incidents.router, prefix="/api")
app.include_router(rules.router, prefix="/api")
app.include_router(cases.router, prefix="/api")
app.include_router(analysis.router, prefix="/api")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
```

- [ ] **Step 8: Run the tests**

Run: `.venv/bin/python -m pytest tests/test_migrations.py -q`
Expected: 3 passed. If `command.check` reports a difference, fix `0001_baseline.py` to match the model, not the other way round.

Run: `.venv/bin/python -m pytest -q`
Expected: 225 passed.

- [ ] **Step 9: Run migrations when the container starts**

Replace the last lines of `backend/Dockerfile`, from `COPY app ./app` on, with:

```dockerfile
COPY alembic.ini .
COPY migrations ./migrations
COPY app ./app

EXPOSE 8000

CMD ["sh", "-c", "python -m app.db.migrate && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
```

- [ ] **Step 10: Commit**

```bash
git add backend/alembic.ini backend/migrations backend/app/db/migrate.py backend/app/main.py backend/requirements.txt backend/Dockerfile backend/tests/test_migrations.py
git commit -m "Move schema changes to Alembic so auth tables can reach existing databases"
```

---

### Task 2: Audit log core (table, hash chain, record, verify)

**Files:**
- Create: `backend/app/audit/__init__.py` (empty), `backend/app/audit/chain.py`, `backend/app/audit/service.py`, `backend/migrations/versions/0002_audit_log.py`
- Modify: `backend/app/db/models.py`, `backend/app/db/session.py`
- Test: `backend/tests/test_audit_chain.py`

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_audit_chain.py`:

```python
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import func, select, text
from sqlalchemy.orm import sessionmaker

from app.audit.chain import GENESIS_HASH
from app.audit.service import Actor, record, record_failure, verify_chain
from app.db.models import AuditLogORM
from app.db.session import Base, make_engine

ACTOR = Actor(user_id=7, email="ann@lab.example", ip="10.0.0.5")


def _append_three(db) -> None:
    record(db, ACTOR, "incident.create", target_type="incident", target_id="INC-1")
    record(db, ACTOR, "import.cases", target_type="incident", target_id="INC-1", details={"rows": 4})
    record(db, ACTOR, "analysis.run", target_type="incident", target_id="INC-1")
    db.commit()


def test_entries_form_a_chain_from_the_genesis_hash(db_session):
    _append_three(db_session)

    entries = db_session.scalars(select(AuditLogORM).order_by(AuditLogORM.seq)).all()

    assert [entry.seq for entry in entries] == [1, 2, 3]
    assert entries[0].prev_hash == GENESIS_HASH
    assert entries[1].prev_hash == entries[0].hash
    assert entries[2].prev_hash == entries[1].hash
    assert entries[1].details == {"rows": 4}
    assert entries[0].actor_email == "ann@lab.example" and entries[0].ip == "10.0.0.5"


def test_verify_reports_an_intact_chain_and_its_head(db_session):
    _append_three(db_session)

    report = verify_chain(db_session)

    assert report.problem is None
    assert report.checked == 3
    assert report.head_seq == 3
    assert report.head_hash == db_session.scalar(select(AuditLogORM.hash).where(AuditLogORM.seq == 3))


def test_verify_reports_an_empty_log_as_intact(db_session):
    report = verify_chain(db_session)

    assert report.problem is None and report.checked == 0 and report.head_seq is None


def test_verify_detects_a_changed_entry(db_session):
    _append_three(db_session)
    db_session.execute(text("UPDATE audit_log SET details = '{\"rows\": 999}' WHERE seq = 2"))
    db_session.commit()

    report = verify_chain(db_session)

    assert report.problem_seq == 2
    assert "hash" in report.problem


def test_verify_detects_an_entry_deleted_from_the_middle(db_session):
    _append_three(db_session)
    db_session.execute(text("DELETE FROM audit_log WHERE seq = 2"))
    db_session.commit()

    report = verify_chain(db_session)

    assert report.problem_seq == 3
    assert "sequence" in report.problem


def test_verify_detects_a_rewritten_hash(db_session):
    _append_three(db_session)
    db_session.execute(text("UPDATE audit_log SET hash = :forged WHERE seq = 2"), {"forged": "f" * 64})
    db_session.commit()

    report = verify_chain(db_session)

    assert report.problem_seq == 2


def test_record_failure_discards_the_request_work_but_keeps_the_audit_row(db_session):
    record(db_session, ACTOR, "incident.create", target_type="incident", target_id="INC-LOST")

    record_failure(db_session, ACTOR, "import.cases", outcome="error", target_type="incident", target_id="INC-1")

    rows = db_session.scalars(select(AuditLogORM)).all()
    assert [(row.seq, row.action, row.outcome) for row in rows] == [(1, "import.cases", "error")]


def test_concurrent_appends_never_fork_the_chain(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'chain.db'}")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)

    def append_many(worker: int) -> None:
        for index in range(50):
            with session_factory() as db:
                # A read first, like every request, before the append.
                db.scalar(select(func.count()).select_from(AuditLogORM))
                record(db, Actor(user_id=None, email=f"worker-{worker}"), "test.append", details={"index": index})
                db.commit()

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(append_many, range(4)))

    with session_factory() as db:
        report = verify_chain(db)
    assert report.problem is None
    assert report.checked == 200
```

- [ ] **Step 2: Run them to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_audit_chain.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.audit'`.

- [ ] **Step 3: Add the model**

In `backend/app/db/models.py`, change the imports to:

```python
from sqlalchemy import JSON, DateTime, Float, Integer, String
```

and append:

```python
class AuditLogORM(Base):
    __tablename__ = "audit_log"

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime)
    actor_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    actor_email: Mapped[str] = mapped_column(String)
    action: Mapped[str] = mapped_column(String)
    target_type: Mapped[str | None] = mapped_column(String, nullable=True)
    target_id: Mapped[str | None] = mapped_column(String, nullable=True)
    outcome: Mapped[str] = mapped_column(String)
    ip: Mapped[str | None] = mapped_column(String, nullable=True)
    details: Mapped[dict] = mapped_column(JSON)
    prev_hash: Mapped[str] = mapped_column(String)
    hash: Mapped[str] = mapped_column(String)
```

- [ ] **Step 4: Add the migration**

`backend/migrations/versions/0002_audit_log.py`:

```python
"""Append-only, hash-chained audit log."""

import sqlalchemy as sa
from alembic import op

revision = "0002_audit_log"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "audit_log",
        sa.Column("seq", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("occurred_at", sa.DateTime(), nullable=False),
        sa.Column("actor_user_id", sa.Integer(), nullable=True),
        sa.Column("actor_email", sa.String(), nullable=False),
        sa.Column("action", sa.String(), nullable=False),
        sa.Column("target_type", sa.String(), nullable=True),
        sa.Column("target_id", sa.String(), nullable=True),
        sa.Column("outcome", sa.String(), nullable=False),
        sa.Column("ip", sa.String(), nullable=True),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("prev_hash", sa.String(), nullable=False),
        sa.Column("hash", sa.String(), nullable=False),
        sa.PrimaryKeyConstraint("seq"),
    )


def downgrade() -> None:
    op.drop_table("audit_log")
```

- [ ] **Step 5: Write the chain hashing**

`backend/app/audit/chain.py`:

```python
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
```

- [ ] **Step 6: Write the audit service**

`backend/app/audit/service.py`:

```python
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
```

- [ ] **Step 7: Start every SQLite transaction with the write lock**

In `backend/app/db/session.py`, change `from sqlalchemy import create_engine` to `from sqlalchemy import create_engine, event`, and replace `make_engine` with:

```python
def make_engine(database_url: str):
    connect_args = {}
    extra_kwargs = {}
    if database_url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
        if database_url == "sqlite:///:memory:":
            extra_kwargs["poolclass"] = StaticPool
    engine = create_engine(database_url, connect_args=connect_args, **extra_kwargs)
    if database_url.startswith("sqlite"):
        _begin_immediate(engine)
    return engine


def _begin_immediate(engine) -> None:
    # Every request appends to the audit chain, which reads the chain head
    # first. Taking SQLite's write lock at BEGIN means two requests can never
    # read the same head and fork the chain.
    @event.listens_for(engine, "connect")
    def _let_sqlalchemy_emit_begin(dbapi_connection, _connection_record):
        dbapi_connection.isolation_level = None

    @event.listens_for(engine, "begin")
    def _begin(connection):
        connection.exec_driver_sql("BEGIN IMMEDIATE")
```

- [ ] **Step 8: Run the tests**

Run: `.venv/bin/python -m pytest tests/test_audit_chain.py tests/test_migrations.py -q`
Expected: all pass.

- [ ] **Step 9: Check that the lock is what keeps the chain from forking**

Temporarily comment out the `_begin_immediate(engine)` call and run `.venv/bin/python -m pytest tests/test_audit_chain.py::test_concurrent_appends_never_fork_the_chain -q` three times. Expected: at least one run FAILs, with `IntegrityError` (duplicate `seq`) or `database is locked`. If all three pass, raise `range(50)` to `range(200)` and try again. Restore the call.

- [ ] **Step 10: Run the whole suite**

Run: `.venv/bin/python -m pytest -q`
Expected: all pass (233).

- [ ] **Step 11: Commit**

```bash
git add backend/app/audit backend/app/db/models.py backend/app/db/session.py backend/migrations/versions/0002_audit_log.py backend/tests/test_audit_chain.py
git commit -m "Add a hash-chained audit log so later changes to it can be detected"
```

---

### Task 3: Users, sessions and the login factors (service layer)

**Files:**
- Create: `backend/app/auth/__init__.py` (empty), `backend/app/auth/roles.py`, `backend/app/auth/passwords.py`, `backend/app/auth/totp.py`, `backend/app/auth/service.py`, `backend/migrations/versions/0003_users_sessions.py`, `backend/tests/auth_helpers.py`
- Modify: `backend/app/db/models.py`, `backend/requirements.txt`, `backend/tests/conftest.py`
- Test: `backend/tests/test_auth_service.py`

- [ ] **Step 1: Install and pin the dependencies**

```bash
.venv/bin/pip install argon2-cffi pyotp cryptography
.venv/bin/pip freeze | grep -iE '^(argon2-cffi|argon2-cffi-bindings|cffi|pycparser|pyotp|cryptography)=='
```

Append the printed lines to `backend/requirements.txt`.

- [ ] **Step 2: Give the test run an encryption key and a controllable clock**

In `backend/tests/conftest.py`, directly after the `os.environ.setdefault("DATABASE_URL", ...)` line, add:

```python
from cryptography.fernet import Fernet  # noqa: E402

os.environ.setdefault("TOTP_ENCRYPTION_KEY", Fernet.generate_key().decode())
```

Change `import pytest` in the same file to:

```python
from dataclasses import dataclass
from datetime import datetime, timedelta

import pytest
```

and append:

```python
@dataclass
class FakeClock:
    now: datetime

    def advance(self, **delta: float) -> None:
        self.now += timedelta(**delta)


@pytest.fixture()
def clock(monkeypatch):
    fake = FakeClock(datetime(2026, 9, 28, 12, 0, 0))
    monkeypatch.setattr("app.auth.service.utcnow", lambda: fake.now)
    return fake
```

`backend/tests/auth_helpers.py`:

```python
from datetime import UTC, datetime

import pyotp


def code_at(secret: str, now: datetime) -> str:
    return pyotp.TOTP(secret).at(int(now.replace(tzinfo=UTC).timestamp()))
```

- [ ] **Step 3: Write the failing tests**

`backend/tests/test_auth_service.py`:

```python
import pytest

from app.auth import service as auth_service
from app.auth.passwords import verify_password
from app.auth.roles import Role, has_role
from app.auth.totp import decrypt_secret
from tests.auth_helpers import code_at

EMAIL = "ann@lab.example"


def _user(db, role: Role = Role.REVIEWER):
    user, one_time_password = auth_service.create_user(db, "  Ann@Lab.example ", role)
    db.commit()
    return user, one_time_password


def _enrolled_user(db, clock):
    user, one_time_password = _user(db)
    token = auth_service.login(db, EMAIL, one_time_password).token
    session, _ = auth_service.resolve_session(db, token)
    _, secret = auth_service.begin_enrollment(user)
    assert auth_service.verify_second_factor(session, user, code_at(secret, clock.now)).ok
    db.commit()
    return user, one_time_password, secret


def test_admin_has_every_reviewer_right_but_not_the_reverse():
    assert has_role("admin", Role.REVIEWER)
    assert has_role("admin", Role.ADMIN)
    assert has_role("reviewer", Role.REVIEWER)
    assert not has_role("reviewer", Role.ADMIN)


def test_a_new_user_has_a_normalized_email_and_must_change_the_one_time_password(db_session):
    user, one_time_password = _user(db_session)

    assert user.email == EMAIL
    assert user.must_change_password
    assert not user.totp_enabled
    assert len(one_time_password) >= 12
    assert verify_password(user.password_hash, one_time_password)
    assert one_time_password not in user.password_hash


def test_login_fails_the_same_way_for_an_unknown_email_and_a_wrong_password(db_session):
    _user(db_session)

    unknown = auth_service.login(db_session, "nobody@lab.example", "whatever-password")
    wrong = auth_service.login(db_session, EMAIL, "wrong-password")

    assert unknown.token is None and unknown.failure == "unknown_email"
    assert wrong.token is None and wrong.failure == "bad_password"


def test_login_returns_a_session_that_still_needs_the_second_factor(db_session):
    _, one_time_password = _user(db_session)

    result = auth_service.login(db_session, EMAIL, one_time_password)
    session, _ = auth_service.resolve_session(db_session, result.token)

    assert not session.mfa_verified
    assert session.token_hash != result.token


def test_five_wrong_passwords_lock_the_account_for_fifteen_minutes(db_session, clock):
    _, one_time_password = _user(db_session)
    results = [auth_service.login(db_session, EMAIL, "wrong-password") for _ in range(5)]

    assert [result.locked_now for result in results] == [False, False, False, False, True]
    assert auth_service.login(db_session, EMAIL, one_time_password).failure == "locked"

    clock.advance(minutes=15)
    assert auth_service.login(db_session, EMAIL, one_time_password).token is not None


def test_a_disabled_user_cannot_log_in_and_loses_open_sessions(db_session):
    user, one_time_password = _user(db_session)
    token = auth_service.login(db_session, EMAIL, one_time_password).token

    auth_service.disable_user(db_session, user)

    assert auth_service.login(db_session, EMAIL, one_time_password).failure == "disabled"
    assert auth_service.resolve_session(db_session, token) is None


def test_enrollment_keeps_the_same_secret_until_confirmed_and_stores_it_encrypted(db_session):
    user, _ = _user(db_session)

    first_uri, first_secret = auth_service.begin_enrollment(user)
    second_uri, second_secret = auth_service.begin_enrollment(user)

    assert first_secret == second_secret and first_uri == second_uri
    assert first_secret not in user.totp_secret_encrypted
    assert decrypt_secret(user.totp_secret_encrypted) == first_secret


def test_the_first_valid_code_enables_totp_and_verifies_the_session(db_session, clock):
    user, one_time_password = _user(db_session)
    token = auth_service.login(db_session, EMAIL, one_time_password).token
    session, _ = auth_service.resolve_session(db_session, token)
    _, secret = auth_service.begin_enrollment(user)

    result = auth_service.verify_second_factor(session, user, code_at(secret, clock.now))

    assert result.ok
    assert user.totp_enabled and session.mfa_verified


def test_a_code_cannot_be_used_twice(db_session, clock):
    user, one_time_password, secret = _enrolled_user(db_session, clock)
    token = auth_service.login(db_session, EMAIL, one_time_password).token
    session, _ = auth_service.resolve_session(db_session, token)

    result = auth_service.verify_second_factor(session, user, code_at(secret, clock.now))

    assert not result.ok and result.failure == "bad_code"


def test_a_code_from_the_next_time_step_is_accepted_once_the_clock_moves(db_session, clock):
    user, one_time_password, secret = _enrolled_user(db_session, clock)
    clock.advance(seconds=30)
    token = auth_service.login(db_session, EMAIL, one_time_password).token
    session, _ = auth_service.resolve_session(db_session, token)

    assert auth_service.verify_second_factor(session, user, code_at(secret, clock.now)).ok


def test_five_wrong_codes_lock_the_account(db_session, clock):
    user, one_time_password, secret = _enrolled_user(db_session, clock)
    clock.advance(seconds=30)
    token = auth_service.login(db_session, EMAIL, one_time_password).token
    session, _ = auth_service.resolve_session(db_session, token)

    results = [auth_service.verify_second_factor(session, user, "000000") for _ in range(5)]

    assert results[-1].locked_now
    assert auth_service.verify_second_factor(session, user, code_at(secret, clock.now)).failure == "locked"


@pytest.mark.parametrize(
    ("minutes_idle", "still_valid"),
    [(29, True), (30, False)],
)
def test_a_session_expires_after_thirty_idle_minutes(db_session, clock, minutes_idle, still_valid):
    _, one_time_password = _user(db_session)
    token = auth_service.login(db_session, EMAIL, one_time_password).token

    clock.advance(minutes=minutes_idle)

    assert (auth_service.resolve_session(db_session, token) is not None) == still_valid


def test_a_session_expires_twelve_hours_after_login_even_when_active(db_session, clock):
    _, one_time_password = _user(db_session)
    token = auth_service.login(db_session, EMAIL, one_time_password).token

    for _ in range(35):
        clock.advance(minutes=20)
        assert auth_service.resolve_session(db_session, token) is not None
    clock.advance(minutes=20)

    assert auth_service.resolve_session(db_session, token) is None


def test_changing_the_password_revokes_every_other_session(db_session):
    user, one_time_password = _user(db_session)
    kept_token = auth_service.login(db_session, EMAIL, one_time_password).token
    other_token = auth_service.login(db_session, EMAIL, one_time_password).token
    kept_session, _ = auth_service.resolve_session(db_session, kept_token)

    problem = auth_service.change_password(db_session, kept_session, user, one_time_password, "a-much-longer-password")

    assert problem is None
    assert not user.must_change_password
    assert auth_service.resolve_session(db_session, kept_token) is not None
    assert auth_service.resolve_session(db_session, other_token) is None


@pytest.mark.parametrize(
    ("current", "new", "problem"),
    [
        ("wrong-current-password", "a-much-longer-password", "wrong_current_password"),
        (None, "short", "too_short"),
        (None, None, "unchanged"),
    ],
)
def test_a_password_change_is_refused_for_a_reason(db_session, current, new, problem):
    user, one_time_password = _user(db_session)
    token = auth_service.login(db_session, EMAIL, one_time_password).token
    session, _ = auth_service.resolve_session(db_session, token)

    result = auth_service.change_password(
        db_session, session, user, current or one_time_password, new or one_time_password
    )

    assert result == problem
    assert user.must_change_password


def test_reset_password_returns_a_new_one_time_password_and_revokes_sessions(db_session):
    user, one_time_password = _user(db_session)
    token = auth_service.login(db_session, EMAIL, one_time_password).token

    new_password = auth_service.reset_password(db_session, user)

    assert auth_service.resolve_session(db_session, token) is None
    assert user.must_change_password
    assert auth_service.login(db_session, EMAIL, new_password).token is not None


def test_reset_mfa_clears_the_secret_and_revokes_sessions(db_session, clock):
    user, one_time_password, _ = _enrolled_user(db_session, clock)
    token = auth_service.login(db_session, EMAIL, one_time_password).token

    auth_service.reset_mfa(db_session, user)

    assert not user.totp_enabled and user.totp_secret_encrypted is None
    assert auth_service.resolve_session(db_session, token) is None
```

- [ ] **Step 4: Run them to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_auth_service.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.auth'`.

- [ ] **Step 5: Add the models**

In `backend/app/db/models.py`, change the imports to:

```python
from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String
```

and append:

```python
class UserORM(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String, unique=True)
    password_hash: Mapped[str] = mapped_column(String)
    role: Mapped[str] = mapped_column(String)
    totp_secret_encrypted: Mapped[str | None] = mapped_column(String, nullable=True)
    totp_enabled: Mapped[bool] = mapped_column(Boolean)
    totp_last_used_step: Mapped[int | None] = mapped_column(Integer, nullable=True)
    must_change_password: Mapped[bool] = mapped_column(Boolean)
    failed_password_count: Mapped[int] = mapped_column(Integer)
    failed_totp_count: Mapped[int] = mapped_column(Integer)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    disabled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class SessionORM(Base):
    __tablename__ = "sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    token_hash: Mapped[str] = mapped_column(String, unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    mfa_verified: Mapped[bool] = mapped_column(Boolean)
```

- [ ] **Step 6: Add the migration**

`backend/migrations/versions/0003_users_sessions.py`:

```python
"""Users and their sessions."""

import sqlalchemy as sa
from alembic import op

revision = "0003_users_sessions"
down_revision = "0002_audit_log"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("email", sa.String(), nullable=False),
        sa.Column("password_hash", sa.String(), nullable=False),
        sa.Column("role", sa.String(), nullable=False),
        sa.Column("totp_secret_encrypted", sa.String(), nullable=True),
        sa.Column("totp_enabled", sa.Boolean(), nullable=False),
        sa.Column("totp_last_used_step", sa.Integer(), nullable=True),
        sa.Column("must_change_password", sa.Boolean(), nullable=False),
        sa.Column("failed_password_count", sa.Integer(), nullable=False),
        sa.Column("failed_totp_count", sa.Integer(), nullable=False),
        sa.Column("locked_until", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("disabled_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email"),
    )
    op.create_table(
        "sessions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("token_hash", sa.String(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
        sa.Column("mfa_verified", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index("ix_sessions_user_id", "sessions", ["user_id"])


def downgrade() -> None:
    op.drop_table("sessions")
    op.drop_table("users")
```

- [ ] **Step 7: Write roles, passwords and TOTP**

`backend/app/auth/roles.py`:

```python
from enum import StrEnum


class Role(StrEnum):
    REVIEWER = "reviewer"
    ADMIN = "admin"


_RANK = {Role.REVIEWER: 1, Role.ADMIN: 2}


def has_role(user_role: str, minimum_role: Role) -> bool:
    return _RANK[Role(user_role)] >= _RANK[minimum_role]
```

`backend/app/auth/passwords.py`:

```python
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 1024

_hasher = PasswordHasher()
# Checked against when there is no user, so a login for an unknown email
# takes as long as one for a real account.
_NO_USER_HASH = _hasher.hash("no-user-placeholder-password")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    try:
        matches = _hasher.verify(password_hash or _NO_USER_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return matches and password_hash is not None


def password_problem(new_password: str, current_password: str) -> str | None:
    if len(new_password) < MIN_PASSWORD_LENGTH:
        return "too_short"
    if new_password == current_password:
        return "unchanged"
    return None
```

`backend/app/auth/totp.py`:

```python
import hmac
import os

import pyotp
from cryptography.fernet import Fernet

STEP_SECONDS = 30
ISSUER = "Corrected Result Impact Triage"


def get_fernet() -> Fernet:
    key = os.environ.get("TOTP_ENCRYPTION_KEY")
    if not key:
        raise RuntimeError(
            "TOTP_ENCRYPTION_KEY is not set. Generate one with: "
            "python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'"
        )
    return Fernet(key)


def new_encrypted_secret() -> str:
    return get_fernet().encrypt(pyotp.random_base32().encode()).decode()


def decrypt_secret(encrypted_secret: str) -> str:
    return get_fernet().decrypt(encrypted_secret.encode()).decode()


def provisioning_uri(secret: str, email: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name=ISSUER)


def matching_step(secret: str, code: str, *, unix_time: int, last_used_step: int | None) -> int | None:
    """The time step the code belongs to (allowing one step of clock drift
    either way), or None. Steps at or before the last used one are refused,
    so a code works only once."""
    totp = pyotp.TOTP(secret)
    current_step = unix_time // STEP_SECONDS
    for step in (current_step - 1, current_step, current_step + 1):
        if last_used_step is not None and step <= last_used_step:
            continue
        if hmac.compare_digest(totp.at(step * STEP_SECONDS), code):
            return step
    return None
```

- [ ] **Step 8: Write the auth service**

`backend/app/auth/service.py`:

```python
"""Accounts, sessions and the two login factors. Routes and the CLI do the
auditing, because only they know who is asking and from where."""

import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.auth import totp
from app.auth.passwords import MIN_PASSWORD_LENGTH, hash_password, password_problem, verify_password
from app.auth.roles import Role
from app.db.models import SessionORM, UserORM

SESSION_IDLE_TIMEOUT = timedelta(minutes=30)
SESSION_MAX_AGE = timedelta(hours=12)
MAX_FAILED_ATTEMPTS = 5
LOCKOUT_DURATION = timedelta(minutes=15)

PASSWORD_PROBLEM_MESSAGES = {
    "wrong_current_password": "The current password is wrong.",
    "too_short": f"The new password must be at least {MIN_PASSWORD_LENGTH} characters.",
    "unchanged": "The new password must differ from the current one.",
}


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def normalize_email(email: str) -> str:
    return email.strip().lower()


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def find_user(db: Session, email: str) -> UserORM | None:
    return db.scalar(select(UserORM).where(UserORM.email == normalize_email(email)))


def create_user(db: Session, email: str, role: Role) -> tuple[UserORM, str]:
    one_time_password = secrets.token_urlsafe(12)
    user = UserORM(
        email=normalize_email(email),
        password_hash=hash_password(one_time_password),
        role=role.value,
        totp_enabled=False,
        must_change_password=True,
        failed_password_count=0,
        failed_totp_count=0,
        created_at=utcnow(),
    )
    db.add(user)
    db.flush()
    return user, one_time_password


def issue_session(db: Session, user: UserORM, *, mfa_verified: bool) -> str:
    token = secrets.token_urlsafe(32)
    now = utcnow()
    db.add(
        SessionORM(
            token_hash=hash_token(token),
            user_id=user.id,
            created_at=now,
            last_seen_at=now,
            expires_at=now + SESSION_MAX_AGE,
            mfa_verified=mfa_verified,
        )
    )
    db.flush()
    return token


def resolve_session(db: Session, token: str) -> tuple[SessionORM, UserORM] | None:
    session = db.scalar(select(SessionORM).where(SessionORM.token_hash == hash_token(token)))
    if session is None or session.revoked_at is not None:
        return None
    now = utcnow()
    if now >= session.expires_at or now - session.last_seen_at >= SESSION_IDLE_TIMEOUT:
        return None
    user = db.get(UserORM, session.user_id)
    if user is None or user.disabled_at is not None:
        return None
    session.last_seen_at = now
    return session, user


def revoke_sessions(db: Session, user: UserORM, *, keep: SessionORM | None = None) -> None:
    query = update(SessionORM).where(SessionORM.user_id == user.id, SessionORM.revoked_at.is_(None))
    if keep is not None:
        query = query.where(SessionORM.id != keep.id)
    db.execute(query.values(revoked_at=utcnow()))


def _is_locked(user: UserORM, now: datetime) -> bool:
    return user.locked_until is not None and now < user.locked_until


@dataclass
class LoginResult:
    user: UserORM | None
    token: str | None = None
    failure: str | None = None
    locked_now: bool = False


def login(db: Session, email: str, password: str) -> LoginResult:
    user = find_user(db, email)
    now = utcnow()
    # Always hash, so the response time does not reveal which check failed.
    password_matches = verify_password(user.password_hash if user else None, password)
    if user is None:
        return LoginResult(user=None, failure="unknown_email")
    if user.disabled_at is not None:
        return LoginResult(user=user, failure="disabled")
    if _is_locked(user, now):
        return LoginResult(user=user, failure="locked")
    if not password_matches:
        user.failed_password_count += 1
        if user.failed_password_count >= MAX_FAILED_ATTEMPTS:
            user.failed_password_count = 0
            user.locked_until = now + LOCKOUT_DURATION
            return LoginResult(user=user, failure="bad_password", locked_now=True)
        return LoginResult(user=user, failure="bad_password")
    user.failed_password_count = 0
    return LoginResult(user=user, token=issue_session(db, user, mfa_verified=False))


def begin_enrollment(user: UserORM) -> tuple[str, str]:
    """(provisioning URI, secret). Until the first code is confirmed, calling
    this again returns the same secret, so reloading the page keeps the QR
    code the user already scanned."""
    if user.totp_secret_encrypted is None:
        user.totp_secret_encrypted = totp.new_encrypted_secret()
    secret = totp.decrypt_secret(user.totp_secret_encrypted)
    return totp.provisioning_uri(secret, user.email), secret


@dataclass
class SecondFactorResult:
    ok: bool
    failure: str | None = None
    locked_now: bool = False


def verify_second_factor(session: SessionORM, user: UserORM, code: str) -> SecondFactorResult:
    now = utcnow()
    if _is_locked(user, now):
        return SecondFactorResult(ok=False, failure="locked")
    if user.totp_secret_encrypted is None:
        return SecondFactorResult(ok=False, failure="not_enrolled")
    step = totp.matching_step(
        totp.decrypt_secret(user.totp_secret_encrypted),
        code.replace(" ", ""),
        unix_time=int(now.replace(tzinfo=UTC).timestamp()),
        last_used_step=user.totp_last_used_step,
    )
    if step is None:
        user.failed_totp_count += 1
        if user.failed_totp_count >= MAX_FAILED_ATTEMPTS:
            user.failed_totp_count = 0
            user.locked_until = now + LOCKOUT_DURATION
            return SecondFactorResult(ok=False, failure="bad_code", locked_now=True)
        return SecondFactorResult(ok=False, failure="bad_code")
    user.totp_last_used_step = step
    user.failed_totp_count = 0
    user.totp_enabled = True
    session.mfa_verified = True
    return SecondFactorResult(ok=True)


def change_password(
    db: Session, session: SessionORM, user: UserORM, current_password: str, new_password: str
) -> str | None:
    if not verify_password(user.password_hash, current_password):
        return "wrong_current_password"
    problem = password_problem(new_password, current_password)
    if problem is not None:
        return problem
    user.password_hash = hash_password(new_password)
    user.must_change_password = False
    revoke_sessions(db, user, keep=session)
    return None


def logout(session: SessionORM) -> None:
    session.revoked_at = utcnow()


def disable_user(db: Session, user: UserORM) -> None:
    user.disabled_at = utcnow()
    revoke_sessions(db, user)


def reset_mfa(db: Session, user: UserORM) -> None:
    user.totp_secret_encrypted = None
    user.totp_enabled = False
    user.totp_last_used_step = None
    revoke_sessions(db, user)


def reset_password(db: Session, user: UserORM) -> str:
    one_time_password = secrets.token_urlsafe(12)
    user.password_hash = hash_password(one_time_password)
    user.must_change_password = True
    user.failed_password_count = 0
    user.locked_until = None
    revoke_sessions(db, user)
    return one_time_password
```

- [ ] **Step 9: Run the tests**

Run: `.venv/bin/python -m pytest tests/test_auth_service.py tests/test_migrations.py -q`
Expected: all pass.

- [ ] **Step 10: Check that the reuse guard is what refuses a replayed code**

Temporarily change `if last_used_step is not None and step <= last_used_step:` in `totp.py` to `if False:`. Run `.venv/bin/python -m pytest tests/test_auth_service.py::test_a_code_cannot_be_used_twice -q`. Expected: FAIL. Restore the line.

- [ ] **Step 11: Run the whole suite and commit**

Run: `.venv/bin/python -m pytest -q`
Expected: all pass.

```bash
git add backend/app/auth backend/app/db/models.py backend/migrations/versions/0003_users_sessions.py backend/requirements.txt backend/tests/conftest.py backend/tests/auth_helpers.py backend/tests/test_auth_service.py
git commit -m "Add accounts, sessions and TOTP so the API can tell who is calling"
```

---

### Task 4: Auth API and the test client fixtures

**Files:**
- Create: `backend/app/auth/dependencies.py`, `backend/app/api/auth.py`, `backend/scripts/auth_helper.py`
- Modify: `backend/app/main.py`, `backend/tests/api/conftest.py`
- Test: `backend/tests/api/test_auth_api.py`

- [ ] **Step 1: Give the API tests a file database, an anonymous client and signed-in tokens**

The API tests move from `:memory:` to a file per test. With `BEGIN IMMEDIATE`, the shared single connection of `StaticPool` cannot hold two transactions, and a file database is what production uses anyway.

`backend/scripts/auth_helper.py`:

```python
"""Scripts and tests that already have direct database access skip the
login flow and sign a user in directly."""

from sqlalchemy.orm import Session

from app.auth import service as auth_service
from app.auth.roles import Role


def create_signed_in_user(db: Session, email: str, role: Role) -> str:
    user, _ = auth_service.create_user(db, email, role)
    user.totp_enabled = True
    user.must_change_password = False
    return auth_service.issue_session(db, user, mfa_verified=True)
```

Replace the whole of `backend/tests/api/conftest.py` with:

```python
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.auth.roles import Role
from app.db import models as _models  # noqa: F401  (registers ORM tables on Base.metadata)
from app.db.session import Base, get_db, make_engine
from app.main import app
from scripts.auth_helper import create_signed_in_user

ADMIN_EMAIL = "admin@lab.example"


@pytest.fixture()
def session_factory(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'api.db'}")
    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine)
    engine.dispose()


@pytest.fixture()
def anonymous_client(session_factory):
    def override_get_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def signed_in_token(session_factory):
    def issue(email: str, role: Role) -> str:
        with session_factory() as db:
            token = create_signed_in_user(db, email, role)
            db.commit()
        return token

    return issue


@pytest.fixture()
def client(anonymous_client, signed_in_token):
    anonymous_client.headers["Authorization"] = f"Bearer {signed_in_token(ADMIN_EMAIL, Role.ADMIN)}"
    return anonymous_client
```

Run: `.venv/bin/python -m pytest -q`
Expected: all pass (the header is ignored until Task 6).

- [ ] **Step 2: Write the failing API tests**

`backend/tests/api/test_auth_api.py`:

```python
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.auth import service as auth_service
from app.auth.roles import Role
from app.db.models import AuditLogORM
from app.main import app
from tests.auth_helpers import code_at

EMAIL = "rita@lab.example"


@pytest.fixture()
def one_time_password(session_factory):
    with session_factory() as db:
        _, password = auth_service.create_user(db, EMAIL, Role.REVIEWER)
        db.commit()
    return password


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _login(client, password: str) -> dict:
    response = client.post("/api/auth/login", json={"email": EMAIL, "password": password})
    assert response.status_code == 200, response.text
    return response.json()


def _enroll_and_verify(client, token: str, clock) -> str:
    secret = client.post("/api/auth/mfa/enroll", headers=_bearer(token)).json()["secret"]
    response = client.post("/api/auth/mfa", headers=_bearer(token), json={"code": code_at(secret, clock.now)})
    assert response.status_code == 200, response.text
    return secret


def _actions(session_factory) -> list[tuple[str, str]]:
    with session_factory() as db:
        return [(row.action, row.outcome) for row in db.scalars(select(AuditLogORM).order_by(AuditLogORM.seq))]


def test_the_api_refuses_to_start_without_an_encryption_key(monkeypatch):
    monkeypatch.delenv("TOTP_ENCRYPTION_KEY")

    with pytest.raises(RuntimeError, match="TOTP_ENCRYPTION_KEY"):
        with TestClient(app):
            pass


def test_first_login_goes_through_enrollment_then_a_password_change(anonymous_client, one_time_password, clock):
    login = _login(anonymous_client, one_time_password)
    assert login["next_step"] == "enroll"
    token = login["token"]

    enrollment = anonymous_client.post("/api/auth/mfa/enroll", headers=_bearer(token)).json()
    assert enrollment["provisioning_uri"].startswith("otpauth://totp/")
    assert enrollment["secret"] in enrollment["provisioning_uri"]

    verified = anonymous_client.post(
        "/api/auth/mfa", headers=_bearer(token), json={"code": code_at(enrollment["secret"], clock.now)}
    ).json()
    assert verified == {
        "email": EMAIL,
        "role": "reviewer",
        "mfa_verified": True,
        "must_change_password": True,
        "totp_enabled": True,
    }

    changed = anonymous_client.post(
        "/api/auth/password",
        headers=_bearer(token),
        json={"current_password": one_time_password, "new_password": "a-much-longer-password"},
    )
    assert changed.status_code == 200
    assert changed.json()["must_change_password"] is False


def test_a_second_login_asks_for_a_code_instead_of_enrollment(anonymous_client, one_time_password, clock):
    _enroll_and_verify(anonymous_client, _login(anonymous_client, one_time_password)["token"], clock)

    assert _login(anonymous_client, one_time_password)["next_step"] == "mfa"


def test_unknown_email_and_wrong_password_get_the_same_answer(anonymous_client, one_time_password):
    unknown = anonymous_client.post("/api/auth/login", json={"email": "nobody@lab.example", "password": "x" * 12})
    wrong = anonymous_client.post("/api/auth/login", json={"email": EMAIL, "password": "x" * 12})

    assert unknown.status_code == wrong.status_code == 401
    assert unknown.json() == wrong.json()


def test_login_attempts_are_audited_including_the_lockout(anonymous_client, one_time_password, session_factory):
    for _ in range(5):
        anonymous_client.post("/api/auth/login", json={"email": EMAIL, "password": "x" * 12})

    assert _actions(session_factory) == [("auth.login", "denied")] * 5 + [("auth.locked", "denied")]


def test_a_locked_account_is_refused_with_the_usual_answer(anonymous_client, one_time_password, clock):
    for _ in range(5):
        anonymous_client.post("/api/auth/login", json={"email": EMAIL, "password": "x" * 12})

    response = anonymous_client.post("/api/auth/login", json={"email": EMAIL, "password": one_time_password})

    assert response.status_code == 401
    clock.advance(minutes=15)
    assert anonymous_client.post("/api/auth/login", json={"email": EMAIL, "password": one_time_password}).status_code == 200


def test_a_wrong_code_is_a_422_and_a_locked_account_a_429(anonymous_client, one_time_password, clock):
    token = _login(anonymous_client, one_time_password)["token"]
    anonymous_client.post("/api/auth/mfa/enroll", headers=_bearer(token))

    statuses = [
        anonymous_client.post("/api/auth/mfa", headers=_bearer(token), json={"code": "000000"}).status_code
        for _ in range(6)
    ]

    assert statuses == [422, 422, 422, 422, 422, 429]


def test_a_code_cannot_be_replayed(anonymous_client, one_time_password, clock):
    first_token = _login(anonymous_client, one_time_password)["token"]
    secret = _enroll_and_verify(anonymous_client, first_token, clock)
    second_token = _login(anonymous_client, one_time_password)["token"]

    response = anonymous_client.post(
        "/api/auth/mfa", headers=_bearer(second_token), json={"code": code_at(secret, clock.now)}
    )

    assert response.status_code == 422


def test_enrollment_is_refused_once_totp_is_set_up(anonymous_client, one_time_password, clock):
    token = _login(anonymous_client, one_time_password)["token"]
    _enroll_and_verify(anonymous_client, token, clock)

    assert anonymous_client.post("/api/auth/mfa/enroll", headers=_bearer(token)).status_code == 409


def test_a_password_change_needs_the_second_factor_first(anonymous_client, one_time_password):
    token = _login(anonymous_client, one_time_password)["token"]

    response = anonymous_client.post(
        "/api/auth/password",
        headers=_bearer(token),
        json={"current_password": one_time_password, "new_password": "a-much-longer-password"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "mfa_required"


def test_a_too_short_password_is_refused_with_a_readable_message(anonymous_client, one_time_password, clock):
    token = _login(anonymous_client, one_time_password)["token"]
    _enroll_and_verify(anonymous_client, token, clock)

    response = anonymous_client.post(
        "/api/auth/password", headers=_bearer(token), json={"current_password": one_time_password, "new_password": "short"}
    )

    assert response.status_code == 422
    assert response.json()["detail"] == "The new password must be at least 12 characters."


def test_logout_revokes_the_session(anonymous_client, one_time_password):
    token = _login(anonymous_client, one_time_password)["token"]

    assert anonymous_client.post("/api/auth/logout", headers=_bearer(token)).status_code == 204
    assert anonymous_client.get("/api/auth/me", headers=_bearer(token)).status_code == 401


def test_me_without_a_token_is_a_401(anonymous_client):
    assert anonymous_client.get("/api/auth/me").status_code == 401


def test_the_client_ip_is_taken_from_the_last_forwarded_for_entry(anonymous_client, one_time_password, session_factory):
    anonymous_client.post(
        "/api/auth/login",
        json={"email": EMAIL, "password": one_time_password},
        headers={"X-Forwarded-For": "203.0.113.9, 198.51.100.4"},
    )

    with session_factory() as db:
        assert db.scalar(select(AuditLogORM.ip)) == "198.51.100.4"
```

- [ ] **Step 3: Run them to verify they fail**

Run: `.venv/bin/python -m pytest tests/api/test_auth_api.py -q`
Expected: FAIL; most with `404 Not Found` from `/api/auth/login`, and the startup test with `DID NOT RAISE`.

- [ ] **Step 4: Write the dependencies**

`backend/app/auth/dependencies.py`:

```python
from dataclasses import dataclass
from typing import Annotated, NoReturn

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.audit.service import Actor
from app.auth import service as auth_service
from app.auth.roles import Role, has_role
from app.db.models import SessionORM, UserORM
from app.db.session import get_db


@dataclass
class AuthContext:
    session: SessionORM
    user: UserORM
    ip: str | None

    @property
    def actor(self) -> Actor:
        return Actor(user_id=self.user.id, email=self.user.email, ip=self.ip)


def client_ip(request: Request) -> str | None:
    # The last entry is the hop closest to us (the frontend, or a reverse
    # proxy in front of it); earlier entries are whatever the client sent.
    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for:
        return forwarded_for.split(",")[-1].strip() or None
    return request.client.host if request.client else None


def deny(db: Session, request: Request, actor: Actor, status_code: int, reason: str) -> NoReturn:
    audit.record_failure(
        db,
        actor,
        "access.denied",
        outcome="denied",
        target_type="route",
        target_id=f"{request.method} {request.url.path}",
        details={"reason": reason},
    )
    raise HTTPException(status_code=status_code, detail=reason)


def _bearer_token(request: Request) -> str | None:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer":
        return None
    return token.strip() or None


def current_session(request: Request, db: Session = Depends(get_db)) -> AuthContext:
    """Any live session, including one that has not passed the second factor
    yet. Only the /api/auth routes accept that; everything else uses
    require_user."""
    ip = client_ip(request)
    token = _bearer_token(request)
    resolved = auth_service.resolve_session(db, token) if token else None
    if resolved is None:
        deny(db, request, Actor(user_id=None, email="anonymous", ip=ip), 401, "not_authenticated")
    session, user = resolved
    return AuthContext(session=session, user=user, ip=ip)


def require_user(minimum_role: Role):
    def dependency(
        request: Request, context: AuthContext = Depends(current_session), db: Session = Depends(get_db)
    ) -> AuthContext:
        if not context.session.mfa_verified:
            deny(db, request, context.actor, 401, "mfa_required")
        if context.user.must_change_password:
            deny(db, request, context.actor, 403, "password_change_required")
        if not has_role(context.user.role, minimum_role):
            deny(db, request, context.actor, 403, "insufficient_role")
        return context

    # Read by the test that checks every route is protected.
    dependency.required_role = minimum_role
    return dependency


Reviewer = Annotated[AuthContext, Depends(require_user(Role.REVIEWER))]
Admin = Annotated[AuthContext, Depends(require_user(Role.ADMIN))]
```

- [ ] **Step 5: Write the auth routes**

`backend/app/api/auth.py`:

```python
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.audit.service import Actor
from app.auth import service as auth_service
from app.auth.dependencies import AuthContext, client_ip, current_session, deny
from app.auth.passwords import MAX_PASSWORD_LENGTH
from app.auth.roles import Role
from app.db.session import get_db

router = APIRouter(prefix="/auth", tags=["auth"])

INVALID_LOGIN = "Invalid email or password"


class LoginRequest(BaseModel):
    email: str = Field(max_length=320)
    password: str = Field(max_length=MAX_PASSWORD_LENGTH)


class LoginResponse(BaseModel):
    token: str
    next_step: Literal["mfa", "enroll"]


class CodeRequest(BaseModel):
    code: str = Field(max_length=16)


class EnrollmentResponse(BaseModel):
    provisioning_uri: str
    secret: str


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(max_length=MAX_PASSWORD_LENGTH)
    new_password: str = Field(max_length=MAX_PASSWORD_LENGTH)


class CurrentUser(BaseModel):
    email: str
    role: Role
    mfa_verified: bool
    must_change_password: bool
    totp_enabled: bool


def _current_user(context: AuthContext) -> CurrentUser:
    return CurrentUser(
        email=context.user.email,
        role=Role(context.user.role),
        mfa_verified=context.session.mfa_verified,
        must_change_password=context.user.must_change_password,
        totp_enabled=context.user.totp_enabled,
    )


@router.post("/login", response_model=LoginResponse)
def login(body: LoginRequest, request: Request, db: Session = Depends(get_db)) -> LoginResponse:
    result = auth_service.login(db, body.email, body.password)
    user = result.user
    actor = Actor(
        user_id=user.id if user else None,
        email=user.email if user else auth_service.normalize_email(body.email),
        ip=client_ip(request),
    )
    if result.token is None or user is None:
        # Committed, not rolled back: the failure counter and lock must stick.
        audit.record(db, actor, "auth.login", outcome="denied", details={"reason": result.failure})
        if result.locked_now:
            audit.record(db, actor, "auth.locked", outcome="denied", details={"factor": "password"})
        db.commit()
        raise HTTPException(status_code=401, detail=INVALID_LOGIN)
    audit.record(db, actor, "auth.login")
    db.commit()
    return LoginResponse(token=result.token, next_step="mfa" if user.totp_enabled else "enroll")


@router.post("/mfa/enroll", response_model=EnrollmentResponse)
def enroll(context: AuthContext = Depends(current_session), db: Session = Depends(get_db)) -> EnrollmentResponse:
    if context.user.totp_enabled:
        raise HTTPException(status_code=409, detail="Two-factor authentication is already set up")
    provisioning_uri, secret = auth_service.begin_enrollment(context.user)
    audit.record(db, context.actor, "auth.mfa_enrollment_started")
    db.commit()
    return EnrollmentResponse(provisioning_uri=provisioning_uri, secret=secret)


@router.post("/mfa", response_model=CurrentUser)
def verify_second_factor(
    body: CodeRequest, context: AuthContext = Depends(current_session), db: Session = Depends(get_db)
) -> CurrentUser:
    was_enabled = context.user.totp_enabled
    result = auth_service.verify_second_factor(context.session, context.user, body.code)
    if not result.ok:
        audit.record(db, context.actor, "auth.mfa", outcome="denied", details={"reason": result.failure})
        if result.locked_now:
            audit.record(db, context.actor, "auth.locked", outcome="denied", details={"factor": "totp"})
        db.commit()
        if result.failure == "locked":
            raise HTTPException(status_code=429, detail="locked")
        raise HTTPException(status_code=422, detail="invalid_code")
    audit.record(db, context.actor, "auth.mfa")
    if not was_enabled:
        audit.record(db, context.actor, "auth.mfa_enrolled")
    db.commit()
    return _current_user(context)


@router.post("/password", response_model=CurrentUser)
def change_password(
    body: PasswordChangeRequest,
    request: Request,
    context: AuthContext = Depends(current_session),
    db: Session = Depends(get_db),
) -> CurrentUser:
    if not context.session.mfa_verified:
        deny(db, request, context.actor, 401, "mfa_required")
    problem = auth_service.change_password(
        db, context.session, context.user, body.current_password, body.new_password
    )
    if problem is not None:
        audit.record(db, context.actor, "auth.password_change", outcome="denied", details={"reason": problem})
        db.commit()
        raise HTTPException(status_code=422, detail=auth_service.PASSWORD_PROBLEM_MESSAGES[problem])
    audit.record(db, context.actor, "auth.password_change")
    db.commit()
    return _current_user(context)


@router.post("/logout", status_code=204)
def logout(context: AuthContext = Depends(current_session), db: Session = Depends(get_db)) -> Response:
    auth_service.logout(context.session)
    audit.record(db, context.actor, "auth.logout")
    db.commit()
    return Response(status_code=204)


@router.get("/me", response_model=CurrentUser)
def me(context: AuthContext = Depends(current_session), db: Session = Depends(get_db)) -> CurrentUser:
    # Not audited: the frontend calls this on every page. The commit keeps
    # the session's last_seen_at, i.e. the idle timeout, up to date.
    user = _current_user(context)
    db.commit()
    return user
```

- [ ] **Step 6: Register the router and refuse to start without a key**

Replace the whole of `backend/app/main.py` with:

```python
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import analysis, auth, cases, incidents, rules
from app.auth.totp import get_fernet


@asynccontextmanager
async def lifespan(app: FastAPI):
    get_fernet()  # raises without TOTP_ENCRYPTION_KEY, so a misconfigured API never starts
    yield


app = FastAPI(title="Corrected Result Impact Triage", lifespan=lifespan)

app.include_router(auth.router, prefix="/api")
app.include_router(incidents.router, prefix="/api")
app.include_router(rules.router, prefix="/api")
app.include_router(cases.router, prefix="/api")
app.include_router(analysis.router, prefix="/api")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
```

- [ ] **Step 7: Run the tests**

Run: `.venv/bin/python -m pytest tests/api/test_auth_api.py -q`
Expected: all pass.

Run: `.venv/bin/python -m pytest -q`
Expected: all pass.

- [ ] **Step 8: Commit**

```bash
git add backend/app/auth/dependencies.py backend/app/api/auth.py backend/app/main.py backend/scripts/auth_helper.py backend/tests/api/conftest.py backend/tests/api/test_auth_api.py
git commit -m "Expose login, TOTP and password change over the API, audited"
```

---

### Task 5: User administration CLI and verify-audit

**Files:**
- Create: `backend/app/cli.py`
- Test: `backend/tests/test_cli.py`

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_cli.py`:

```python
import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import sessionmaker

from app import cli
from app.auth import service as auth_service
from app.auth.passwords import verify_password
from app.db.models import AuditLogORM
from app.db.session import Base, make_engine

EMAIL = "ann@lab.example"


@pytest.fixture()
def cli_db(tmp_path, monkeypatch):
    engine = make_engine(f"sqlite:///{tmp_path / 'cli.db'}")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    monkeypatch.setattr(cli, "SessionLocal", session_factory)
    yield session_factory
    engine.dispose()


def _printed_password(output: str) -> str:
    return output.strip().splitlines()[-1].split(": ", 1)[1]


def _audit(session_factory) -> list[tuple[str, str, str | None]]:
    with session_factory() as db:
        rows = db.scalars(select(AuditLogORM).order_by(AuditLogORM.seq))
        return [(row.action, row.actor_email, row.target_id) for row in rows]


def test_create_user_prints_a_one_time_password_and_audits_it(cli_db, capsys):
    assert cli.main(["create-user", "--email", "Ann@Lab.example", "--role", "admin"]) == 0

    password = _printed_password(capsys.readouterr().out)
    with cli_db() as db:
        user = auth_service.find_user(db, EMAIL)
        assert user.role == "admin" and user.must_change_password
        assert verify_password(user.password_hash, password)
    assert _audit(cli_db) == [("user.create", "cli", EMAIL)]


def test_create_user_refuses_an_existing_email(cli_db, capsys):
    cli.main(["create-user", "--email", EMAIL, "--role", "reviewer"])

    assert cli.main(["create-user", "--email", EMAIL, "--role", "admin"]) == 1
    assert "already exists" in capsys.readouterr().err


def test_commands_on_an_unknown_user_fail(cli_db, capsys):
    assert cli.main(["disable-user", "--email", "nobody@lab.example"]) == 1
    assert "No user" in capsys.readouterr().err


def test_disable_user_ends_the_users_sessions(cli_db):
    cli.main(["create-user", "--email", EMAIL, "--role", "reviewer"])
    with cli_db() as db:
        token = auth_service.issue_session(db, auth_service.find_user(db, EMAIL), mfa_verified=True)
        db.commit()

    assert cli.main(["disable-user", "--email", EMAIL]) == 0

    with cli_db() as db:
        assert auth_service.resolve_session(db, token) is None
    assert _audit(cli_db)[-1] == ("user.disable", "cli", EMAIL)


def test_reset_password_prints_a_new_one_time_password(cli_db, capsys):
    cli.main(["create-user", "--email", EMAIL, "--role", "reviewer"])
    capsys.readouterr()

    assert cli.main(["reset-password", "--email", EMAIL]) == 0

    password = _printed_password(capsys.readouterr().out)
    with cli_db() as db:
        assert auth_service.login(db, EMAIL, password).token is not None
    assert _audit(cli_db)[-1] == ("user.reset_password", "cli", EMAIL)


def test_reset_mfa_clears_totp(cli_db):
    cli.main(["create-user", "--email", EMAIL, "--role", "reviewer"])
    with cli_db() as db:
        user = auth_service.find_user(db, EMAIL)
        auth_service.begin_enrollment(user)
        user.totp_enabled = True
        db.commit()

    assert cli.main(["reset-mfa", "--email", EMAIL]) == 0

    with cli_db() as db:
        assert not auth_service.find_user(db, EMAIL).totp_enabled
    assert _audit(cli_db)[-1] == ("user.reset_mfa", "cli", EMAIL)


def test_issue_token_refuses_a_user_who_still_has_a_one_time_password(cli_db, capsys):
    cli.main(["create-user", "--email", EMAIL, "--role", "admin"])

    assert cli.main(["issue-token", "--email", EMAIL]) == 1
    assert "one-time password" in capsys.readouterr().err


def test_issue_token_prints_a_verified_session_token(cli_db, capsys):
    cli.main(["create-user", "--email", EMAIL, "--role", "admin"])
    with cli_db() as db:
        auth_service.find_user(db, EMAIL).must_change_password = False
        db.commit()
    capsys.readouterr()

    assert cli.main(["issue-token", "--email", EMAIL]) == 0

    token = capsys.readouterr().out.strip()
    with cli_db() as db:
        session, _ = auth_service.resolve_session(db, token)
        assert session.mfa_verified
    assert _audit(cli_db)[-1] == ("user.issue_token", "cli", EMAIL)


def test_verify_audit_reports_an_intact_log(cli_db, capsys):
    cli.main(["create-user", "--email", EMAIL, "--role", "admin"])
    capsys.readouterr()

    assert cli.main(["verify-audit"]) == 0
    assert "intact: 1 entries" in capsys.readouterr().out


def test_verify_audit_fails_on_a_changed_entry(cli_db, capsys):
    cli.main(["create-user", "--email", EMAIL, "--role", "admin"])
    with cli_db() as db:
        db.execute(text("UPDATE audit_log SET actor_email = 'someone-else' WHERE seq = 1"))
        db.commit()

    assert cli.main(["verify-audit"]) == 2
    assert "seq 1" in capsys.readouterr().out
```

- [ ] **Step 2: Run them to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_cli.py -q`
Expected: FAIL with `ImportError: cannot import name 'cli' from 'app'`.

- [ ] **Step 3: Write the CLI**

`backend/app/cli.py`:

```python
"""Operator commands. They need shell access to the server, and every change
they make to a user is written to the audit log with the actor "cli".

    python -m app.cli create-user --email ann@lab.example --role admin
    python -m app.cli verify-audit
"""

import argparse
import sys
from collections.abc import Callable

from sqlalchemy.orm import Session

from app.audit import service as audit
from app.audit.service import CLI_ACTOR
from app.auth import service as auth_service
from app.auth.roles import Role
from app.db.models import UserORM
from app.db.session import SessionLocal


def _existing_user(db: Session, email: str) -> UserORM | None:
    user = auth_service.find_user(db, email)
    if user is None:
        print(f"No user with email {auth_service.normalize_email(email)}.", file=sys.stderr)
    return user


def _audit_user_change(db: Session, action: str, user: UserORM, details: dict | None = None) -> None:
    audit.record(db, CLI_ACTOR, action, target_type="user", target_id=user.email, details=details)
    db.commit()


def create_user(db: Session, args: argparse.Namespace) -> int:
    if auth_service.find_user(db, args.email) is not None:
        print(f"A user with email {auth_service.normalize_email(args.email)} already exists.", file=sys.stderr)
        return 1
    user, one_time_password = auth_service.create_user(db, args.email, Role(args.role))
    _audit_user_change(db, "user.create", user, {"role": user.role})
    print(f"Created {user.role} {user.email}.")
    print(f"One-time password: {one_time_password}")
    return 0


def disable_user(db: Session, args: argparse.Namespace) -> int:
    user = _existing_user(db, args.email)
    if user is None:
        return 1
    auth_service.disable_user(db, user)
    _audit_user_change(db, "user.disable", user)
    print(f"Disabled {user.email} and ended their sessions.")
    return 0


def reset_mfa(db: Session, args: argparse.Namespace) -> int:
    user = _existing_user(db, args.email)
    if user is None:
        return 1
    auth_service.reset_mfa(db, user)
    _audit_user_change(db, "user.reset_mfa", user)
    print(f"Cleared two-factor authentication for {user.email}. They set it up again at their next login.")
    return 0


def reset_password(db: Session, args: argparse.Namespace) -> int:
    user = _existing_user(db, args.email)
    if user is None:
        return 1
    one_time_password = auth_service.reset_password(db, user)
    _audit_user_change(db, "user.reset_password", user)
    print(f"Reset the password for {user.email} and ended their sessions.")
    print(f"One-time password: {one_time_password}")
    return 0


def issue_token(db: Session, args: argparse.Namespace) -> int:
    user = _existing_user(db, args.email)
    if user is None:
        return 1
    if user.disabled_at is not None or user.must_change_password:
        print(
            f"{user.email} is disabled or still has a one-time password. Sign in through the web first.",
            file=sys.stderr,
        )
        return 1
    token = auth_service.issue_session(db, user, mfa_verified=True)
    _audit_user_change(db, "user.issue_token", user)
    print(token)
    return 0


def verify_audit(db: Session, _args: argparse.Namespace) -> int:
    report = audit.verify_chain(db)
    if report.problem is not None:
        print(f"Audit log BROKEN at seq {report.problem_seq}: {report.problem}")
        print(f"The {report.checked} entries before it are intact.")
        return 2
    print(f"Audit log intact: {report.checked} entries.")
    if report.head_seq is not None:
        print(f"Latest entry: seq {report.head_seq}, hash {report.head_hash}")
        print("Keep this line somewhere outside the server: it is how a truncated log is noticed.")
    return 0


COMMANDS: dict[str, Callable[[Session, argparse.Namespace], int]] = {
    "create-user": create_user,
    "disable-user": disable_user,
    "reset-mfa": reset_mfa,
    "reset-password": reset_password,
    "issue-token": issue_token,
    "verify-audit": verify_audit,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create-user")
    create.add_argument("--email", required=True)
    create.add_argument("--role", required=True, choices=[role.value for role in Role])
    for name in ("disable-user", "reset-mfa", "reset-password", "issue-token"):
        commands.add_parser(name).add_argument("--email", required=True)
    commands.add_parser("verify-audit")
    args = parser.parse_args(argv)

    with SessionLocal() as db:
        return COMMANDS[args.command](db, args)


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Run the tests and the suite**

Run: `.venv/bin/python -m pytest tests/test_cli.py -q`
Expected: all pass.

Run: `.venv/bin/python -m pytest -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add backend/app/cli.py backend/tests/test_cli.py
git commit -m "Add an operator CLI so users are managed without a web admin surface"
```

---

### Task 6: Protect and audit every data route

**Files:**
- Modify: `backend/app/api/incidents.py`, `backend/app/api/rules.py`, `backend/app/api/cases.py`, `backend/app/api/analysis.py`
- Create: `backend/tests/api/route_inventory.py`
- Test: `backend/tests/api/test_route_protection.py`, `backend/tests/api/test_route_audit.py`

- [ ] **Step 1: Write the route inventory helper**

`backend/tests/api/route_inventory.py`:

```python
from fastapi.routing import APIRoute

from app.auth.roles import Role
from app.main import app

OPEN_PATHS = {
    "/health",
    "/api/auth/login",
    "/api/auth/mfa/enroll",
    "/api/auth/mfa",
    "/api/auth/password",
    "/api/auth/logout",
    "/api/auth/me",
}


def api_routes() -> list[APIRoute]:
    return [route for route in app.routes if isinstance(route, APIRoute)]


def required_role(route: APIRoute) -> Role | None:
    pending = list(route.dependant.dependencies)
    while pending:
        dependant = pending.pop()
        role = getattr(dependant.call, "required_role", None)
        if role is not None:
            return role
        pending.extend(dependant.dependencies)
    return None


def protected_endpoints() -> set[tuple[str, str]]:
    return {
        (method, route.path)
        for route in api_routes()
        if required_role(route) is not None
        for method in route.methods
    }
```

- [ ] **Step 2: Write the failing protection tests**

`backend/tests/api/test_route_protection.py`:

```python
import re

import pytest
from sqlalchemy import select

from app.auth import service as auth_service
from app.auth.roles import Role
from app.db.models import AuditLogORM
from tests.api.route_inventory import OPEN_PATHS, api_routes, protected_endpoints, required_role
from tests.api.test_incidents_api import INCIDENT_PAYLOAD

ADMIN_ONLY = {
    ("POST", "/api/incidents"),
    ("POST", "/api/rules"),
    ("POST", "/api/incidents/{incident_id}/cases/import"),
}


def _concrete(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "x", path)


def test_every_route_requires_a_role_or_is_explicitly_open():
    unprotected = [route.path for route in api_routes() if route.path not in OPEN_PATHS and required_role(route) is None]

    assert unprotected == []


def test_the_open_list_names_only_routes_that_exist():
    assert OPEN_PATHS <= {route.path for route in api_routes()}


def test_the_admin_only_routes_are_exactly_the_writes():
    admin_only = {
        (method, route.path)
        for route in api_routes()
        if required_role(route) == Role.ADMIN
        for method in route.methods
    }

    assert admin_only == ADMIN_ONLY


@pytest.mark.parametrize(("method", "path"), sorted(protected_endpoints()))
def test_every_protected_route_refuses_a_request_without_a_session(anonymous_client, method, path):
    response = anonymous_client.request(method, _concrete(path))

    assert response.status_code == 401
    assert response.json()["detail"] == "not_authenticated"


def test_a_session_without_the_second_factor_is_refused(anonymous_client, session_factory):
    with session_factory() as db:
        user, _ = auth_service.create_user(db, "half@lab.example", Role.ADMIN)
        user.must_change_password = False
        token = auth_service.issue_session(db, user, mfa_verified=False)
        db.commit()

    response = anonymous_client.get("/api/incidents", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401
    assert response.json()["detail"] == "mfa_required"


def test_a_user_with_a_one_time_password_is_sent_to_change_it(anonymous_client, session_factory):
    with session_factory() as db:
        user, _ = auth_service.create_user(db, "new@lab.example", Role.ADMIN)
        user.totp_enabled = True
        token = auth_service.issue_session(db, user, mfa_verified=True)
        db.commit()

    response = anonymous_client.get("/api/incidents", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 403
    assert response.json()["detail"] == "password_change_required"


def test_a_reviewer_can_read_and_analyze_but_not_write(client, signed_in_token, session_factory):
    client.post("/api/incidents", json=INCIDENT_PAYLOAD)
    reviewer = {"Authorization": f"Bearer {signed_in_token('rev@lab.example', Role.REVIEWER)}"}

    assert client.get("/api/incidents", headers=reviewer).status_code == 200
    assert client.post("/api/incidents/INC-K-001/analyze", headers=reviewer).status_code == 200
    denied = client.post("/api/rules", json={}, headers=reviewer)

    assert denied.status_code == 403
    assert denied.json()["detail"] == "insufficient_role"
    with session_factory() as db:
        last = db.scalars(select(AuditLogORM).order_by(AuditLogORM.seq.desc()).limit(1)).one()
    assert (last.action, last.outcome, last.actor_email, last.target_id) == (
        "access.denied",
        "denied",
        "rev@lab.example",
        "POST /api/rules",
    )
```

Note: `client.post("/api/rules", json={}, ...)` has an invalid body. It returns 403 rather than 422 only because FastAPI runs dependencies before it validates the body. If this FastAPI version validates first, send a valid `RULE_PAYLOAD` from `tests.api.test_rules_api` instead.

- [ ] **Step 3: Write the failing audit tests**

`backend/tests/api/test_route_audit.py`:

```python
import io

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.audit import service as audit_service
from app.db.models import AuditLogORM
from app.main import app
from tests.api.conftest import ADMIN_EMAIL
from tests.api.route_inventory import protected_endpoints
from tests.api.test_analysis_api import DEMO_CSV, _seed_demo_incident
from tests.api.test_incidents_api import INCIDENT_PAYLOAD
from tests.api.test_rules_api import RULE_PAYLOAD

# (method, route template, concrete url, expected action)
READ_AND_ANALYZE_ROUTES = [
    ("GET", "/api/incidents", "/api/incidents", "incident.list"),
    ("GET", "/api/incidents/{incident_id}", "/api/incidents/INC-K-001", "incident.view"),
    ("GET", "/api/rules", "/api/rules", "rule.list"),
    ("GET", "/api/rules/{rule_id}", "/api/rules/RULE-K-V3", "rule.view"),
    ("GET", "/api/incidents/{incident_id}/cases", "/api/incidents/INC-K-001/cases", "case.list"),
    ("GET", "/api/incidents/{incident_id}/cases/page", "/api/incidents/INC-K-001/cases/page", "case.list"),
    ("GET", "/api/incidents/{incident_id}/cases/{case_id}", "/api/incidents/INC-K-001/cases/A", "case.view"),
    ("POST", "/api/incidents/{incident_id}/analyze", "/api/incidents/INC-K-001/analyze", "analysis.run"),
    (
        "POST",
        "/api/incidents/{incident_id}/cases/{case_id}/analyze",
        "/api/incidents/INC-K-001/cases/A/analyze",
        "analysis.run",
    ),
    ("GET", "/api/incidents/{incident_id}/results", "/api/incidents/INC-K-001/results", "result.list"),
    ("GET", "/api/incidents/{incident_id}/results/export", "/api/incidents/INC-K-001/results/export", "result.export"),
    ("GET", "/api/incidents/{incident_id}/cases/{case_id}/result", "/api/incidents/INC-K-001/cases/A/result", "result.view"),
    (
        "GET",
        "/api/incidents/{incident_id}/cases/{case_id}/results",
        "/api/incidents/INC-K-001/cases/A/results",
        "result.history",
    ),
    ("GET", "/api/results/{result_id}/evidence", "/api/results/{result_id}/evidence", "evidence.view"),
]
WRITE_ROUTES = {
    ("POST", "/api/incidents"),
    ("POST", "/api/rules"),
    ("POST", "/api/incidents/{incident_id}/cases/import"),
}
AUDIT_ROUTES: set[tuple[str, str]] = set()


def _last_seq(session_factory) -> int:
    with session_factory() as db:
        return db.scalar(select(func.max(AuditLogORM.seq))) or 0


def _rows_after(session_factory, seq: int) -> list[AuditLogORM]:
    with session_factory() as db:
        return list(db.scalars(select(AuditLogORM).where(AuditLogORM.seq > seq).order_by(AuditLogORM.seq)))


def test_every_protected_route_has_an_audit_test():
    tested = {(method, template) for method, template, _, _ in READ_AND_ANALYZE_ROUTES} | WRITE_ROUTES | AUDIT_ROUTES

    assert tested == protected_endpoints()


@pytest.mark.parametrize(("method", "template", "url", "action"), READ_AND_ANALYZE_ROUTES)
def test_each_read_and_analysis_route_writes_exactly_one_audit_row(client, session_factory, method, template, url, action):
    _seed_demo_incident(client)
    client.post("/api/incidents/INC-K-001/analyze")
    result_id = client.get("/api/incidents/INC-K-001/cases/A/result").json()["id"]
    before = _last_seq(session_factory)

    response = client.request(method, url.format(result_id=result_id))

    assert response.status_code == 200, response.text
    rows = _rows_after(session_factory, before)
    assert [(row.action, row.outcome, row.actor_email) for row in rows] == [(action, "success", ADMIN_EMAIL)]


def test_creating_an_incident_and_a_rule_is_audited(client, session_factory):
    client.post("/api/incidents", json=INCIDENT_PAYLOAD)
    client.post("/api/rules", json=RULE_PAYLOAD)

    rows = _rows_after(session_factory, 0)

    assert [(row.action, row.target_type, row.target_id) for row in rows] == [
        ("incident.create", "incident", "INC-K-001"),
        ("rule.create", "rule", "RULE-K-V3"),
    ]


def test_an_import_is_audited_with_the_file_hash_and_row_count(client, session_factory):
    client.post("/api/incidents", json=INCIDENT_PAYLOAD)
    before = _last_seq(session_factory)

    client.post(
        "/api/incidents/INC-K-001/cases/import",
        files={"file": ("cases.csv", io.BytesIO(DEMO_CSV.encode()), "text/csv")},
    )

    [row] = _rows_after(session_factory, before)
    assert (row.action, row.outcome, row.target_id) == ("import.cases", "success", "INC-K-001")
    assert row.details["rows"] == 4
    assert len(row.details["file_sha256"]) == 64
    assert row.details["file_name"] == "cases.csv"


def test_a_rejected_import_is_audited_as_an_error_and_imports_nothing(client, session_factory):
    client.post("/api/incidents", json=INCIDENT_PAYLOAD)
    before = _last_seq(session_factory)

    response = client.post(
        "/api/incidents/INC-K-001/cases/import",
        files={"file": ("bad.csv", io.BytesIO(b"case_id\nA\n"), "text/csv")},
    )

    assert response.status_code == 422
    [row] = _rows_after(session_factory, before)
    assert (row.action, row.outcome) == ("import.cases", "error")
    assert row.details["status"] == 422
    assert client.get("/api/incidents/INC-K-001/cases").json() == []


def test_a_change_that_rolls_back_leaves_no_audit_row(client, session_factory):
    client.post("/api/incidents", json=INCIDENT_PAYLOAD)
    before = _last_seq(session_factory)
    failing_client = TestClient(app, raise_server_exceptions=False)
    failing_client.headers.update(client.headers)

    response = failing_client.post("/api/incidents", json=INCIDENT_PAYLOAD)

    assert response.status_code == 500
    assert _rows_after(session_factory, before) == []


def test_a_request_fails_when_its_audit_row_cannot_be_written(client, monkeypatch):
    def unavailable(*_args, **_kwargs):
        raise RuntimeError("audit store unavailable")

    failing_client = TestClient(app, raise_server_exceptions=False)
    failing_client.headers.update(client.headers)
    monkeypatch.setattr(audit_service, "record", unavailable)

    response = failing_client.post("/api/incidents", json=INCIDENT_PAYLOAD)

    monkeypatch.undo()
    assert response.status_code == 500
    assert client.get("/api/incidents").json() == []
```

- [ ] **Step 4: Run them to verify they fail**

Run: `.venv/bin/python -m pytest tests/api/test_route_protection.py tests/api/test_route_audit.py -q`
Expected: FAIL. `test_every_route_requires_a_role_or_is_explicitly_open` lists every data route, and the audit tests find no rows.

- [ ] **Step 5: Protect and audit the incident routes**

Replace the whole of `backend/app/api/incidents.py` with:

```python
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
```

- [ ] **Step 6: Protect and audit the rule routes**

Replace the whole of `backend/app/api/rules.py` with:

```python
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
```

- [ ] **Step 7: Protect and audit the case routes**

In `backend/app/api/cases.py`:

Replace the imports at the top with:

```python
import hashlib
from typing import NoReturn
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.auth.dependencies import Admin, AuthContext, Reviewer
from app.db.session import get_db
from app.domain.enums import MaterialityStatus
from app.domain.models import CaseListPage, CaseListPageItem, HistoricalCase
from app.services import incident_service
from app.services.import_service import CaseImportError, parse_cases_csv
```

Replace `import_cases` with:

```python
def _reject_import(
    db: Session, user: AuthContext, incident_id: str, details: dict, status_code: int, errors: list[str]
) -> NoReturn:
    audit.record_failure(
        db,
        user.actor,
        "import.cases",
        outcome="error",
        target_type="incident",
        target_id=incident_id,
        details={**details, "status": status_code, "error_count": len(errors)},
    )
    raise HTTPException(status_code=status_code, detail={"errors": errors})


@router.post("/incidents/{incident_id}/cases/import", response_model=list[HistoricalCase], status_code=201)
def import_cases(
    incident_id: str,
    user: Admin,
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

    content = file.file.read()
    import_details = {
        "file_name": file.filename,
        "file_sha256": hashlib.sha256(content).hexdigest(),
        "timezone": timezone,
    }

    naive_timezone = None
    if timezone is not None:
        try:
            naive_timezone = ZoneInfo(timezone)
        except (ZoneInfoNotFoundError, ValueError):
            _reject_import(db, user, incident_id, import_details, 422, [f"Unknown timezone '{timezone}'"])

    try:
        cases = parse_cases_csv(content, incident=incident, naive_timezone=naive_timezone)
    except CaseImportError as error:
        _reject_import(db, user, incident_id, import_details, 422, error.errors)

    existing = incident_service.find_existing_case_ids(db, incident_id, [case.id for case in cases])
    if existing:
        _reject_import(
            db,
            user,
            incident_id,
            import_details,
            409,
            [f"case_id '{case_id}' already exists in this incident" for case_id in existing],
        )
    audit.record(
        db,
        user.actor,
        "import.cases",
        target_type="incident",
        target_id=incident_id,
        details={**import_details, "rows": len(cases)},
    )
    return incident_service.add_cases(db, cases)
```

Replace `list_cases` with:

```python
@router.get("/incidents/{incident_id}/cases", response_model=list[HistoricalCase])
def list_cases(incident_id: str, user: Reviewer, db: Session = Depends(get_db)) -> list[HistoricalCase]:
    if incident_service.get_incident(db, incident_id) is None:
        raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found")
    cases = incident_service.list_cases_for_incident(db, incident_id)
    audit.record(
        db, user.actor, "case.list", target_type="incident", target_id=incident_id, details={"count": len(cases)}
    )
    db.commit()
    return cases
```

In `get_cases_page`, add `user: Reviewer,` as the second parameter (after `incident_id: str,`), and insert these lines directly before `return CaseListPage(`:

```python
    audit.record(
        db,
        user.actor,
        "case.list",
        target_type="incident",
        target_id=incident_id,
        details={"page": page, "page_size": page_size, "status": status_value},
    )
    db.commit()
```

Replace `get_case` with (keep the comment above it):

```python
@router.get("/incidents/{incident_id}/cases/{case_id}", response_model=HistoricalCase)
def get_case(incident_id: str, case_id: str, user: Reviewer, db: Session = Depends(get_db)) -> HistoricalCase:
    case = incident_service.get_case(db, incident_id, case_id)
    if case is None:
        raise HTTPException(status_code=404, detail=f"Case '{case_id}' not found in incident '{incident_id}'")
    audit.record(db, user.actor, "case.view", target_type="case", target_id=f"{incident_id}/{case_id}")
    db.commit()
    return case
```

- [ ] **Step 8: Protect and audit the analysis routes**

In `backend/app/api/analysis.py`, add to the imports:

```python
from app.audit import service as audit
from app.auth.dependencies import Reviewer
```

and replace every route function with:

```python
@router.post("/incidents/{incident_id}/analyze", response_model=list[AnalysisResult])
def analyze_incident(incident_id: str, user: Reviewer, db: Session = Depends(get_db)) -> list[AnalysisResult]:
    if incident_service.get_incident(db, incident_id) is None:
        raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found")
    audit.record(db, user.actor, "analysis.run", target_type="incident", target_id=incident_id)
    return incident_service.run_incident_analysis(db, incident_id)


@router.post("/incidents/{incident_id}/cases/{case_id}/analyze", response_model=AnalysisResult)
def analyze_case(incident_id: str, case_id: str, user: Reviewer, db: Session = Depends(get_db)) -> AnalysisResult:
    if incident_service.get_case(db, incident_id, case_id) is None:
        raise HTTPException(status_code=404, detail=f"Case '{case_id}' not found in incident '{incident_id}'")
    audit.record(db, user.actor, "analysis.run", target_type="case", target_id=f"{incident_id}/{case_id}")
    return incident_service.run_case_analysis(db, incident_id, case_id)


@router.get("/incidents/{incident_id}/results", response_model=list[AnalysisResult])
def get_incident_results(
    incident_id: str, user: Reviewer, status: MaterialityStatus | None = None, db: Session = Depends(get_db)
) -> list[AnalysisResult]:
    if incident_service.get_incident(db, incident_id) is None:
        raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found")
    status_value = status.value if status is not None else None
    results = incident_service.list_results_for_incident(db, incident_id, status=status_value)
    audit.record(
        db,
        user.actor,
        "result.list",
        target_type="incident",
        target_id=incident_id,
        details={"status": status_value, "count": len(results)},
    )
    db.commit()
    return results


@router.get("/incidents/{incident_id}/results/export")
def export_incident_results(
    incident_id: str, user: Reviewer, status: MaterialityStatus | None = None, db: Session = Depends(get_db)
) -> Response:
    incident = incident_service.get_incident(db, incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found")
    status_value = status.value if status is not None else None
    rules_by_id = {rule.id: rule for rule in incident_service.list_rules(db)}
    entries = []
    for case, result in incident_service.list_latest_results_with_cases(db, incident_id, status=status_value):
        rule = rules_by_id.get(result.historical_rule_id) if result.historical_rule_id else None
        entries.append((result, case, build_evidence_package(result=result, case=case, incident=incident, rule=rule)))
    csv_text = export_results_csv(entries)
    audit.record(
        db,
        user.actor,
        "result.export",
        target_type="incident",
        target_id=incident_id,
        details={"status": status_value, "rows": len(entries)},
    )
    db.commit()
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{incident_id}_results.csv"'},
    )


@router.get("/incidents/{incident_id}/cases/{case_id}/result", response_model=AnalysisResult)
def get_case_result(incident_id: str, case_id: str, user: Reviewer, db: Session = Depends(get_db)) -> AnalysisResult:
    result = incident_service.latest_result_for_case(db, incident_id, case_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"No analysis result for case '{case_id}'")
    audit.record(db, user.actor, "result.view", target_type="case", target_id=f"{incident_id}/{case_id}")
    db.commit()
    return result


@router.get("/incidents/{incident_id}/cases/{case_id}/results", response_model=list[AnalysisResult])
def get_case_results(
    incident_id: str, case_id: str, user: Reviewer, db: Session = Depends(get_db)
) -> list[AnalysisResult]:
    results = incident_service.results_for_case(db, incident_id, case_id)
    audit.record(
        db,
        user.actor,
        "result.history",
        target_type="case",
        target_id=f"{incident_id}/{case_id}",
        details={"count": len(results)},
    )
    db.commit()
    return results


@router.get("/results/{result_id}/evidence", response_model=EvidencePackage)
def get_evidence(result_id: str, user: Reviewer, db: Session = Depends(get_db)) -> EvidencePackage:
    result = incident_service.get_result(db, result_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"Result '{result_id}' not found")

    case = incident_service.get_case(db, result.incident_id, result.case_id)
    incident = incident_service.get_incident(db, result.incident_id)
    rule = incident_service.get_rule(db, result.historical_rule_id) if result.historical_rule_id else None

    package = build_evidence_package(result=result, case=case, incident=incident, rule=rule)
    audit.record(db, user.actor, "evidence.view", target_type="result", target_id=result_id)
    db.commit()
    return package
```

- [ ] **Step 9: Run the new tests and the whole suite**

Run: `.venv/bin/python -m pytest tests/api/test_route_protection.py tests/api/test_route_audit.py -q`
Expected: all pass.

Run: `.venv/bin/python -m pytest -q`
Expected: all pass. The existing API tests go through the admin `client` fixture unchanged.

- [ ] **Step 10: Check that the tests catch a missing guard and a missing audit row**

1. Temporarily remove `user: Reviewer,` from `get_rule` in `rules.py` (and the `audit.record` line that uses it). Run `.venv/bin/python -m pytest tests/api/test_route_protection.py -q`. Expected: `test_every_route_requires_a_role_or_is_explicitly_open` FAILS naming `/api/rules/{rule_id}`. Restore.
2. Temporarily delete the `audit.record(...)` call in `create_incident`. Run `.venv/bin/python -m pytest tests/api/test_route_audit.py -q`. Expected: `test_creating_an_incident_and_a_rule_is_audited` FAILS. Restore.

- [ ] **Step 11: Commit**

```bash
git add backend/app/api/incidents.py backend/app/api/rules.py backend/app/api/cases.py backend/app/api/analysis.py backend/tests/api/route_inventory.py backend/tests/api/test_route_protection.py backend/tests/api/test_route_audit.py
git commit -m "Require a signed-in role on every data route and audit each call"
```

---

### Task 7: Audit log API (list and CSV export)

**Files:**
- Create: `backend/app/api/audit.py`
- Modify: `backend/app/audit/service.py`, `backend/app/main.py`, `backend/tests/api/test_route_protection.py`, `backend/tests/api/test_route_audit.py`
- Test: `backend/tests/api/test_audit_api.py`

- [ ] **Step 1: Write the failing tests**

`backend/tests/api/test_audit_api.py`:

```python
import csv
import io

from app.auth.roles import Role
from tests.api.conftest import ADMIN_EMAIL
from tests.api.test_incidents_api import INCIDENT_PAYLOAD


def test_the_audit_log_lists_newest_first_and_records_that_it_was_read(client):
    client.post("/api/incidents", json=INCIDENT_PAYLOAD)
    client.get("/api/incidents")

    first = client.get("/api/audit").json()
    second = client.get("/api/audit").json()

    assert [item["action"] for item in first["items"]] == ["incident.list", "incident.create"]
    assert second["items"][0]["action"] == "audit.view"
    assert second["items"][0]["actor_email"] == ADMIN_EMAIL
    assert first["total_count"] == 2 and first["total_pages"] == 1


def test_the_audit_log_can_be_filtered_by_action_and_actor(client, signed_in_token):
    client.post("/api/incidents", json=INCIDENT_PAYLOAD)
    reviewer = {"Authorization": f"Bearer {signed_in_token('rev@lab.example', Role.REVIEWER)}"}
    client.get("/api/incidents", headers=reviewer)

    by_action = client.get("/api/audit", params={"action": "incident.create"}).json()
    by_actor = client.get("/api/audit", params={"actor_email": "REV@lab.example"}).json()

    assert [item["action"] for item in by_action["items"]] == ["incident.create"]
    assert [item["action"] for item in by_actor["items"]] == ["incident.list"]


def test_the_audit_log_rejects_an_unsupported_page_size(client):
    assert client.get("/api/audit", params={"page_size": 7}).status_code == 422


def test_a_reviewer_cannot_read_the_audit_log(client, signed_in_token):
    reviewer = {"Authorization": f"Bearer {signed_in_token('rev@lab.example', Role.REVIEWER)}"}

    assert client.get("/api/audit", headers=reviewer).status_code == 403
    assert client.get("/api/audit/export", headers=reviewer).status_code == 403


def test_the_export_defuses_spreadsheet_formulas(client):
    client.post("/api/auth/login", json={"email": "=HYPERLINK(\"http://evil\")", "password": "x" * 12})

    response = client.get("/api/audit/export")

    assert response.status_code == 200
    assert response.headers["content-disposition"] == 'attachment; filename="audit_log.csv"'
    rows = list(csv.DictReader(io.StringIO(response.text)))
    login = next(row for row in rows if row["action"] == "auth.login")
    assert login["actor_email"] == "'=hyperlink(\"http://evil\")"
    assert rows[0]["seq"] == "1"
```

- [ ] **Step 2: Run them to verify they fail**

Run: `.venv/bin/python -m pytest tests/api/test_audit_api.py -q`
Expected: FAIL with `404 Not Found` from `/api/audit`.

- [ ] **Step 3: Add filtered queries and CSV export to the audit service**

In `backend/app/audit/service.py`, replace the imports with:

```python
import csv
import io
import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.audit.chain import GENESIS_HASH, hash_entry
from app.db.models import AuditLogORM
```

and append:

```python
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
```

- [ ] **Step 4: Write the routes**

`backend/app/api/audit.py`:

```python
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
```

In `backend/app/main.py`, change `from app.api import analysis, auth, cases, incidents, rules` to `from app.api import analysis, audit, auth, cases, incidents, rules`, and add `app.include_router(audit.router, prefix="/api")` after the analysis router line.

- [ ] **Step 5: Extend the route inventories**

In `backend/tests/api/test_route_protection.py`, add to `ADMIN_ONLY`:

```python
    ("GET", "/api/audit"),
    ("GET", "/api/audit/export"),
```

In `backend/tests/api/test_route_audit.py`, replace `AUDIT_ROUTES: set[tuple[str, str]] = set()` with:

```python
# Covered by tests/api/test_audit_api.py.
AUDIT_ROUTES = {("GET", "/api/audit"), ("GET", "/api/audit/export")}
```

- [ ] **Step 6: Run the tests and the suite**

Run: `.venv/bin/python -m pytest tests/api/test_audit_api.py tests/api/test_route_protection.py tests/api/test_route_audit.py -q`
Expected: all pass.

Run: `.venv/bin/python -m pytest -q`
Expected: all pass.

- [ ] **Step 7: Check that formula defusing is what the export test sees**

Temporarily make `_spreadsheet_safe` return `text` unchanged. Run `.venv/bin/python -m pytest tests/api/test_audit_api.py::test_the_export_defuses_spreadsheet_formulas -q`. Expected: FAIL. Restore.

- [ ] **Step 8: Commit**

```bash
git add backend/app/api/audit.py backend/app/audit/service.py backend/app/main.py backend/tests/api/test_audit_api.py backend/tests/api/test_route_protection.py backend/tests/api/test_route_audit.py
git commit -m "Let admins read and export the audit log, with formula-safe CSV"
```

---

### Task 8: Scripts that drive the API

**Files:**
- Modify: `backend/scripts/gate30_scale_test.py`, `backend/scripts/gate31_scale_test.py`, `scripts/seed_demo_incident.py`

- [ ] **Step 1: Sign the scale scripts in**

In both `backend/scripts/gate30_scale_test.py` and `backend/scripts/gate31_scale_test.py`, add these imports after `from app.main import app  # noqa: E402`:

```python
from app.auth.roles import Role  # noqa: E402
from app.db.migrate import migrate  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from scripts.auth_helper import create_signed_in_user  # noqa: E402
```

and in `main()`, replace the line `with TestClient(app) as client:` with:

```python
    # The API no longer creates tables on startup, and every route needs a signed-in user.
    migrate(os.environ["DATABASE_URL"])
    with SessionLocal() as db:
        token = create_signed_in_user(db, "scale-test@example.invalid", Role.ADMIN)
        db.commit()
    with TestClient(app) as client:
        client.headers["Authorization"] = f"Bearer {token}"
```

- [ ] **Step 2: Smoke-run one scale script on its smallest scale**

Run from `backend/`: `TOTP_ENCRYPTION_KEY=$(.venv/bin/python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())') .venv/bin/python -c "import scripts.gate31_scale_test as s; s.SCALES[:] = [500]; s.main()"`
Expected: one table row for scale 500, no traceback. Then `rm backend/gate31_scale_test.db` if it is left behind (it is git-ignored).

- [ ] **Step 3: Give the seed script a token**

In `scripts/seed_demo_incident.py`:

Add to the module docstring, before the closing `"""`:

```text

The API needs a signed-in admin. Set TRIAGE_API_TOKEN to the output of
`python -m app.cli issue-token --email <admin email>` (see README).
```

Add `import os` to the imports. After `SAMPLE_DATA_DIR = ...`, add:

```python
TOKEN = os.environ.get("TRIAGE_API_TOKEN", "")
```

In `post_json`, change the headers to `headers={"Content-Type": "application/json", "Authorization": f"Bearer {TOKEN}"}`. In `post_csv`, change them to `headers={"Content-Type": f"multipart/form-data; boundary={boundary}", "Authorization": f"Bearer {TOKEN}"}`.

At the start of `main()`, add:

```python
    if not TOKEN:
        sys.exit("Set TRIAGE_API_TOKEN to a token from `python -m app.cli issue-token --email <admin email>` (see README).")
```

- [ ] **Step 4: Run the suite and commit**

Run: `cd backend && .venv/bin/python -m pytest -q`
Expected: all pass.

```bash
git add backend/scripts/gate30_scale_test.py backend/scripts/gate31_scale_test.py scripts/seed_demo_incident.py
git commit -m "Sign scripts in so they keep working against the protected API"
```

---

### Task 9: Frontend session plumbing

**Files:**
- Create: `frontend/lib/sessionCookie.ts`, `frontend/lib/session.ts`, `frontend/proxy.ts`
- Modify: `frontend/lib/api.ts`, `frontend/lib/types.ts`, `frontend/app/incidents/[incidentId]/results/export/route.ts`

- [ ] **Step 1: Read the local Next.js docs this task relies on**

Read `frontend/node_modules/next/dist/docs/01-app/01-getting-started/16-proxy.md`, `frontend/node_modules/next/dist/docs/01-app/03-api-reference/04-functions/cookies.md` and `.../headers.md`, and `frontend/node_modules/next/dist/docs/01-app/02-guides/authentication.md`. The code below follows them: `cookies()` and `headers()` are async, and cookies can only be set or deleted in a server function or route handler.

- [ ] **Step 2: Add the types**

Append to `frontend/lib/types.ts`:

```ts
export type Role = "reviewer" | "admin";

export interface CurrentUser {
  email: string;
  role: Role;
  mfa_verified: boolean;
  must_change_password: boolean;
  totp_enabled: boolean;
}

export interface LoginResponse {
  token: string;
  next_step: "mfa" | "enroll";
}

export interface Enrollment {
  provisioning_uri: string;
  secret: string;
}

export interface AuditEntry {
  seq: number;
  occurred_at: string;
  actor_user_id: number | null;
  actor_email: string;
  action: string;
  target_type: string | null;
  target_id: string | null;
  outcome: "success" | "denied" | "error";
  ip: string | null;
  details: Record<string, unknown>;
  prev_hash: string;
  hash: string;
}

export interface AuditPage {
  items: AuditEntry[];
  page: number;
  page_size: number;
  total_count: number;
  total_pages: number;
}
```

- [ ] **Step 3: Write the cookie and header helpers**

`frontend/lib/sessionCookie.ts` (no `server-only`: `proxy.ts` imports it too):

```ts
export const SESSION_COOKIE = "triage_session";
```

`frontend/lib/session.ts`:

```ts
import "server-only";

import { cookies, headers } from "next/headers";
import { SESSION_COOKIE } from "@/lib/sessionCookie";

// The backend decides when a session ends (30 idle minutes, 12 hours at
// most); the cookie only has to outlive that.
const SESSION_COOKIE_MAX_AGE_SECONDS = 12 * 60 * 60;

export async function sessionToken(): Promise<string | undefined> {
  return (await cookies()).get(SESSION_COOKIE)?.value;
}

export async function setSessionCookie(token: string): Promise<void> {
  (await cookies()).set(SESSION_COOKIE, token, {
    httpOnly: true,
    secure: process.env.SESSION_COOKIE_SECURE !== "false",
    sameSite: "lax",
    path: "/",
    maxAge: SESSION_COOKIE_MAX_AGE_SECONDS,
  });
}

export async function clearSessionCookie(): Promise<void> {
  (await cookies()).delete(SESSION_COOKIE);
}

export async function backendAuthHeaders(): Promise<Record<string, string>> {
  const token = await sessionToken();
  const forwardedFor = (await headers()).get("x-forwarded-for");
  return {
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...(forwardedFor ? { "X-Forwarded-For": forwardedFor } : {}),
  };
}
```

- [ ] **Step 4: Send the session with every backend call**

In `frontend/lib/api.ts`:

Add to the imports:

```ts
import { redirect } from "next/navigation";
import { backendAuthHeaders } from "@/lib/session";
```

and add `AuditPage` to the `import type { … } from "@/lib/types"` list.

Change `const API_BASE_URL = …` to `export const API_BASE_URL = …`.

Replace `apiFetch` with:

```ts
async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(await backendAuthHeaders()), ...init?.headers },
    cache: "no-store",
  });
  await redirectIfSignedOut(response);

  if (!response.ok) {
    const detail = await response.text().catch(() => "");
    throw new ApiError(response.status, detail || response.statusText);
  }

  return (await response.json()) as T;
}

// 401: the session is gone, or still needs its second factor. 403 with this
// detail: the user is still on a one-time password. Everything else is an
// ordinary error for the caller.
export async function redirectIfSignedOut(response: Response): Promise<void> {
  if (response.status !== 401 && response.status !== 403) return;
  const payload = (await response.clone().json().catch(() => null)) as { detail?: unknown } | null;
  if (response.status === 401) redirect(payload?.detail === "mfa_required" ? "/login/mfa" : "/login");
  if (payload?.detail === "password_change_required") redirect("/login/password");
}
```

In `importCasesCsv`, add `headers: await backendAuthHeaders(),` to the `fetch` options (next to `method: "POST"`), and insert `await redirectIfSignedOut(response);` on the line after the `try { … } catch { … }` block. It must stay outside the `try`, because `redirect()` works by throwing.

Append:

```ts
export interface AuditQuery {
  action?: string;
  actorEmail?: string;
  page: number;
}

export function auditFilterParams(query: Omit<AuditQuery, "page">): URLSearchParams {
  const params = new URLSearchParams();
  if (query.action) params.set("action", query.action);
  if (query.actorEmail) params.set("actor_email", query.actorEmail);
  return params;
}

export function listAuditEntries(query: AuditQuery): Promise<AuditPage> {
  const params = auditFilterParams(query);
  params.set("page", String(query.page));
  return apiFetch<AuditPage>(`/api/audit?${params}`);
}
```

- [ ] **Step 5: Forward the session from the results export**

Replace the whole of `frontend/app/incidents/[incidentId]/results/export/route.ts` with:

```ts
import { NextRequest } from "next/server";
import { API_BASE_URL, redirectIfSignedOut } from "@/lib/api";
import { backendAuthHeaders } from "@/lib/session";

// Proxies the backend's CSV export so the browser never talks to the
// FastAPI server directly (same reasoning as lib/api.ts being server-only).
export async function GET(request: NextRequest, { params }: { params: Promise<{ incidentId: string }> }) {
  const { incidentId } = await params;
  const status = request.nextUrl.searchParams.get("status");
  const query = status ? `?status=${encodeURIComponent(status)}` : "";

  const upstream = await fetch(`${API_BASE_URL}/api/incidents/${encodeURIComponent(incidentId)}/results/export${query}`, {
    headers: await backendAuthHeaders(),
    cache: "no-store",
  });
  await redirectIfSignedOut(upstream);

  if (!upstream.ok) {
    return new Response(await upstream.text(), { status: upstream.status });
  }

  return new Response(upstream.body, {
    status: upstream.status,
    headers: {
      "Content-Type": upstream.headers.get("Content-Type") ?? "text/csv",
      "Content-Disposition": upstream.headers.get("Content-Disposition") ?? "attachment",
    },
  });
}
```

- [ ] **Step 6: Send visitors without a session to the login page**

`frontend/proxy.ts`:

```ts
import { NextResponse, type NextRequest } from "next/server";
import { SESSION_COOKIE } from "@/lib/sessionCookie";

// Only spares a signed-out visitor a broken page. The backend checks the
// session on every call; this never grants anything.
export function proxy(request: NextRequest) {
  if (request.cookies.has(SESSION_COOKIE)) return NextResponse.next();
  return NextResponse.redirect(new URL("/login", request.url));
}

export const config = {
  matcher: ["/((?!login|_next/static|_next/image|favicon.ico).*)"],
};
```

- [ ] **Step 7: Type-check and lint**

Run: `cd frontend && npx tsc --noEmit && npm run lint`
Expected: no errors.

- [ ] **Step 8: Commit**

```bash
git add frontend/lib/sessionCookie.ts frontend/lib/session.ts frontend/proxy.ts frontend/lib/api.ts frontend/lib/types.ts "frontend/app/incidents/[incidentId]/results/export/route.ts"
git commit -m "Forward the session cookie to the backend and redirect when it is gone"
```

---

### Task 10: Login, second factor and password change pages

**Files:**
- Create: `frontend/lib/auth-api.ts`, `frontend/app/login/actions.ts`, `frontend/app/login/page.tsx`, `frontend/app/login/mfa/page.tsx`, `frontend/app/login/password/page.tsx`, `frontend/components/LoginForm.tsx`, `frontend/components/CodeForm.tsx`, `frontend/components/PasswordChangeForm.tsx`
- Modify: `frontend/lib/utils.ts`, `frontend/components/CaseImportForm.tsx`, `frontend/package.json`

- [ ] **Step 1: Install the QR code renderer**

```bash
cd frontend
npm install qrcode
npm install -D @types/qrcode
```

- [ ] **Step 2: Share the form field style**

In `frontend/lib/utils.ts`, append (the file has no semicolons):

```ts
export const fieldClassName =
  "block w-full rounded-lg border border-input bg-transparent px-2.5 py-2 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
```

In `frontend/components/CaseImportForm.tsx`, delete the local `const fieldClassName = …;` declaration and add `import { fieldClassName } from "@/lib/utils";` to the imports.

- [ ] **Step 3: Write the auth API client**

`frontend/lib/auth-api.ts`:

```ts
import "server-only";

import { redirect } from "next/navigation";
import { API_BASE_URL } from "@/lib/api";
import { backendAuthHeaders, sessionToken } from "@/lib/session";
import type { CurrentUser, Enrollment, LoginResponse } from "@/lib/types";

// Unlike apiFetch, these return the expected failures (wrong password,
// wrong code) to the caller instead of throwing or redirecting.
async function authFetch(path: string, init?: RequestInit): Promise<Response> {
  return fetch(`${API_BASE_URL}/api/auth${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(await backendAuthHeaders()), ...init?.headers },
    cache: "no-store",
  });
}

export async function login(email: string, password: string): Promise<LoginResponse | null> {
  const response = await authFetch("/login", { method: "POST", body: JSON.stringify({ email, password }) });
  if (response.status === 401 || response.status === 422) return null;
  if (!response.ok) throw new Error(`Sign-in failed (HTTP ${response.status})`);
  return (await response.json()) as LoginResponse;
}

export async function fetchCurrentUser(): Promise<CurrentUser | null> {
  if (!(await sessionToken())) return null;
  const response = await authFetch("/me");
  if (response.status === 401) return null;
  if (!response.ok) throw new Error(`Could not load the signed-in user (HTTP ${response.status})`);
  return (await response.json()) as CurrentUser;
}

export async function beginEnrollment(): Promise<Enrollment> {
  const response = await authFetch("/mfa/enroll", { method: "POST" });
  if (response.status === 401) redirect("/login");
  if (!response.ok) throw new Error(`Could not start two-factor setup (HTTP ${response.status})`);
  return (await response.json()) as Enrollment;
}

export type CodeCheck = "ok" | "invalid" | "locked";

export async function verifyCode(code: string): Promise<CodeCheck> {
  const response = await authFetch("/mfa", { method: "POST", body: JSON.stringify({ code }) });
  if (response.status === 401) redirect("/login");
  if (response.status === 422) return "invalid";
  if (response.status === 429) return "locked";
  if (!response.ok) throw new Error(`Could not check the code (HTTP ${response.status})`);
  return "ok";
}

export async function changePassword(currentPassword: string, newPassword: string): Promise<string | null> {
  const response = await authFetch("/password", {
    method: "POST",
    body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
  });
  if (response.status === 401) redirect("/login");
  if (response.status === 422) {
    const payload = (await response.json().catch(() => null)) as { detail?: unknown } | null;
    return typeof payload?.detail === "string" ? payload.detail : "The new password was not accepted.";
  }
  if (!response.ok) throw new Error(`Could not change the password (HTTP ${response.status})`);
  return null;
}

export async function logout(): Promise<void> {
  await authFetch("/logout", { method: "POST" });
}
```

- [ ] **Step 4: Write the server actions**

`frontend/app/login/actions.ts`:

```ts
"use server";

import { redirect } from "next/navigation";
import { changePassword, fetchCurrentUser, login, logout, verifyCode } from "@/lib/auth-api";
import { clearSessionCookie, setSessionCookie } from "@/lib/session";

export type FormState = { error: string } | null;

export async function loginAction(_previous: FormState, formData: FormData): Promise<FormState> {
  const email = formData.get("email");
  const password = formData.get("password");
  if (typeof email !== "string" || typeof password !== "string" || !email || !password) {
    return { error: "Enter your email and password." };
  }

  const result = await login(email, password);
  if (!result) return { error: "Invalid email or password." };

  await setSessionCookie(result.token);
  redirect("/login/mfa");
}

export async function verifyCodeAction(_previous: FormState, formData: FormData): Promise<FormState> {
  const code = formData.get("code");
  const digits = typeof code === "string" ? code.replace(/\s/g, "") : "";
  if (!/^\d{6}$/.test(digits)) return { error: "Enter the 6-digit code from your authenticator app." };

  const check = await verifyCode(digits);
  if (check === "invalid") return { error: "That code did not work. Wait for the next code and try again." };
  if (check === "locked") return { error: "Too many attempts. Try again in 15 minutes." };

  const user = await fetchCurrentUser();
  redirect(user?.must_change_password ? "/login/password" : "/");
}

export async function changePasswordAction(_previous: FormState, formData: FormData): Promise<FormState> {
  const current = formData.get("currentPassword");
  const next = formData.get("newPassword");
  const confirm = formData.get("confirmPassword");
  if (typeof current !== "string" || typeof next !== "string" || typeof confirm !== "string" || !current || !next) {
    return { error: "Fill in every field." };
  }
  if (next !== confirm) return { error: "The two new passwords are not the same." };

  const problem = await changePassword(current, next);
  if (problem) return { error: problem };
  redirect("/");
}

export async function logoutAction(): Promise<void> {
  await logout();
  await clearSessionCookie();
  redirect("/login");
}
```

- [ ] **Step 5: Write the three forms**

`frontend/components/LoginForm.tsx`:

```tsx
"use client";

import { useActionState } from "react";
import { loginAction } from "@/app/login/actions";
import { Button } from "@/components/ui/button";
import { fieldClassName } from "@/lib/utils";

export function LoginForm() {
  const [state, formAction, isPending] = useActionState(loginAction, null);

  return (
    <form action={formAction} className="space-y-4">
      <label className="block space-y-1.5">
        <span className="text-sm font-medium">Email</span>
        <input type="email" name="email" autoComplete="username" required autoFocus className={fieldClassName} />
      </label>
      <label className="block space-y-1.5">
        <span className="text-sm font-medium">Password</span>
        <input type="password" name="password" autoComplete="current-password" required className={fieldClassName} />
      </label>
      {state && (
        <p role="alert" className="text-sm text-destructive">
          {state.error}
        </p>
      )}
      <Button type="submit" disabled={isPending}>
        {isPending ? "Signing in…" : "Sign in"}
      </Button>
    </form>
  );
}
```

`frontend/components/CodeForm.tsx`:

```tsx
"use client";

import { useActionState } from "react";
import { verifyCodeAction } from "@/app/login/actions";
import { Button } from "@/components/ui/button";
import { fieldClassName } from "@/lib/utils";

export function CodeForm() {
  const [state, formAction, isPending] = useActionState(verifyCodeAction, null);

  return (
    <form action={formAction} className="space-y-4">
      <label className="block space-y-1.5">
        <span className="text-sm font-medium">6-digit code</span>
        <input
          name="code"
          inputMode="numeric"
          autoComplete="one-time-code"
          required
          autoFocus
          className={fieldClassName}
        />
      </label>
      {state && (
        <p role="alert" className="text-sm text-destructive">
          {state.error}
        </p>
      )}
      <Button type="submit" disabled={isPending}>
        {isPending ? "Checking…" : "Continue"}
      </Button>
    </form>
  );
}
```

`frontend/components/PasswordChangeForm.tsx`:

```tsx
"use client";

import { useActionState } from "react";
import { changePasswordAction } from "@/app/login/actions";
import { Button } from "@/components/ui/button";
import { fieldClassName } from "@/lib/utils";

export function PasswordChangeForm() {
  const [state, formAction, isPending] = useActionState(changePasswordAction, null);

  return (
    <form action={formAction} className="space-y-4">
      <label className="block space-y-1.5">
        <span className="text-sm font-medium">Current password</span>
        <input type="password" name="currentPassword" autoComplete="current-password" required className={fieldClassName} />
      </label>
      <label className="block space-y-1.5">
        <span className="text-sm font-medium">New password (at least 12 characters)</span>
        <input type="password" name="newPassword" autoComplete="new-password" minLength={12} required className={fieldClassName} />
      </label>
      <label className="block space-y-1.5">
        <span className="text-sm font-medium">New password again</span>
        <input type="password" name="confirmPassword" autoComplete="new-password" minLength={12} required className={fieldClassName} />
      </label>
      {state && (
        <p role="alert" className="text-sm text-destructive">
          {state.error}
        </p>
      )}
      <Button type="submit" disabled={isPending}>
        {isPending ? "Saving…" : "Change password"}
      </Button>
    </form>
  );
}
```

- [ ] **Step 6: Write the three pages**

`frontend/app/login/page.tsx`:

```tsx
import { redirect } from "next/navigation";
import { LoginForm } from "@/components/LoginForm";
import { fetchCurrentUser } from "@/lib/auth-api";

export default async function LoginPage() {
  const user = await fetchCurrentUser();
  if (user?.mfa_verified) redirect(user.must_change_password ? "/login/password" : "/");

  return (
    <div className="mx-auto max-w-sm space-y-6">
      <h1 className="text-2xl font-semibold">Sign in</h1>
      <LoginForm />
    </div>
  );
}
```

`frontend/app/login/mfa/page.tsx`:

```tsx
import QRCode from "qrcode";
import { redirect } from "next/navigation";
import { CodeForm } from "@/components/CodeForm";
import { beginEnrollment, fetchCurrentUser } from "@/lib/auth-api";

export default async function SecondFactorPage() {
  const user = await fetchCurrentUser();
  if (!user) redirect("/login");
  if (user.mfa_verified) redirect(user.must_change_password ? "/login/password" : "/");

  if (user.totp_enabled) {
    return (
      <div className="mx-auto max-w-sm space-y-6">
        <h1 className="text-2xl font-semibold">Two-factor code</h1>
        <p className="text-sm text-muted-foreground">Enter the 6-digit code from your authenticator app.</p>
        <CodeForm />
      </div>
    );
  }

  const enrollment = await beginEnrollment();
  const qrCode = await QRCode.toDataURL(enrollment.provisioning_uri, { margin: 1, width: 220 });

  return (
    <div className="mx-auto max-w-sm space-y-6">
      <h1 className="text-2xl font-semibold">Set up two-factor authentication</h1>
      <p className="text-sm text-muted-foreground">
        Scan this code with an authenticator app (for example Microsoft Authenticator or Google Authenticator), then
        enter the 6-digit code it shows.
      </p>
      {/* eslint-disable-next-line @next/next/no-img-element -- a data: URL, nothing for next/image to optimize */}
      <img src={qrCode} alt="QR code for your authenticator app" width={220} height={220} />
      <p className="text-sm text-muted-foreground">
        Can&apos;t scan? Enter this key instead: <code className="break-all font-mono">{enrollment.secret}</code>
      </p>
      <CodeForm />
    </div>
  );
}
```

`frontend/app/login/password/page.tsx`:

```tsx
import { redirect } from "next/navigation";
import { PasswordChangeForm } from "@/components/PasswordChangeForm";
import { fetchCurrentUser } from "@/lib/auth-api";

export default async function PasswordChangePage() {
  const user = await fetchCurrentUser();
  if (!user) redirect("/login");
  if (!user.mfa_verified) redirect("/login/mfa");

  return (
    <div className="mx-auto max-w-sm space-y-6">
      <h1 className="text-2xl font-semibold">Change password</h1>
      {user.must_change_password && (
        <p className="text-sm text-muted-foreground">
          You signed in with a one-time password. Choose your own before you continue.
        </p>
      )}
      <PasswordChangeForm />
    </div>
  );
}
```

- [ ] **Step 7: Type-check, lint and build**

Run: `cd frontend && npx tsc --noEmit && npm run lint && npm run build`
Expected: no errors.

- [ ] **Step 8: Commit**

```bash
git add frontend/lib/auth-api.ts frontend/app/login frontend/components/LoginForm.tsx frontend/components/CodeForm.tsx frontend/components/PasswordChangeForm.tsx frontend/lib/utils.ts frontend/components/CaseImportForm.tsx frontend/package.json frontend/package-lock.json
git commit -m "Add the sign-in, two-factor and password change pages"
```

---

### Task 11: Role-aware navigation and the audit page

**Files:**
- Create: `frontend/app/audit/page.tsx`, `frontend/app/audit/export/route.ts`
- Modify: `frontend/app/layout.tsx`, `frontend/app/incidents/[incidentId]/page.tsx`, `frontend/app/incidents/[incidentId]/import/page.tsx`

- [ ] **Step 1: Show who is signed in, the audit link for admins, and sign-out**

In `frontend/app/layout.tsx`, add to the imports:

```tsx
import { logoutAction } from "@/app/login/actions";
import { fetchCurrentUser } from "@/lib/auth-api";
```

Make the layout async and load the user:

```tsx
export default async function RootLayout({ children }: LayoutProps<"/">) {
  const user = await fetchCurrentUser();

  return (
```

Replace the `<nav …>…</nav>` element with:

```tsx
          <nav className="mx-auto flex w-full max-w-5xl items-center gap-6 px-6 py-3 text-sm">
            <Link href="/" className="font-semibold">
              Corrected Result Impact Triage
            </Link>
            {user?.mfa_verified && (
              <>
                <Link href="/dashboard" className="text-muted-foreground hover:text-foreground">
                  Dashboard
                </Link>
                {user.role === "admin" && (
                  <Link href="/audit" className="text-muted-foreground hover:text-foreground">
                    Audit log
                  </Link>
                )}
                <span className="ml-auto text-muted-foreground">
                  {user.email} · {user.role}
                </span>
                <form action={logoutAction}>
                  <button type="submit" className="text-muted-foreground hover:text-foreground">
                    Sign out
                  </button>
                </form>
              </>
            )}
          </nav>
```

- [ ] **Step 2: Offer the import only to admins**

In `frontend/app/incidents/[incidentId]/page.tsx`, add `import { fetchCurrentUser } from "@/lib/auth-api";`. Change the `Promise.all` line to:

```tsx
  const [cases, results, user] = await Promise.all([
    listCasesForIncident(incidentId),
    listResultsForIncident(incidentId),
    fetchCurrentUser(),
  ]);
```

and wrap the import link:

```tsx
          {user?.role === "admin" && (
            <Link href={`/incidents/${incident.id}/import`} className={buttonVariants({ variant: "outline" })}>
              Import cases
            </Link>
          )}
```

In `frontend/app/incidents/[incidentId]/import/page.tsx`, add `import { fetchCurrentUser } from "@/lib/auth-api";` and, as the first lines of the component body:

```tsx
  const user = await fetchCurrentUser();
  // The backend refuses a reviewer's import anyway; this avoids showing a form that can only fail.
  if (user?.role !== "admin") notFound();
```

- [ ] **Step 3: Write the audit page**

`frontend/app/audit/page.tsx`:

```tsx
import Link from "next/link";
import { notFound } from "next/navigation";
import { buttonVariants } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { auditFilterParams, listAuditEntries } from "@/lib/api";
import { fetchCurrentUser } from "@/lib/auth-api";
import { fieldClassName, formatUtcTimestamp } from "@/lib/utils";

function firstValue(value: string | string[] | undefined): string {
  return (Array.isArray(value) ? value[0] : value) ?? "";
}

export default async function AuditLogPage({ searchParams }: PageProps<"/audit">) {
  const user = await fetchCurrentUser();
  if (user?.role !== "admin") notFound();

  const params = await searchParams;
  const action = firstValue(params.action);
  const actorEmail = firstValue(params.actor_email);
  const page = Math.max(1, Number.parseInt(firstValue(params.page), 10) || 1);

  const auditPage = await listAuditEntries({ action, actorEmail, page });
  const filters = auditFilterParams({ action, actorEmail });
  const pageHref = (target: number) => {
    const query = new URLSearchParams(filters);
    query.set("page", String(target));
    return `/audit?${query}`;
  };

  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold">Audit log</h1>
          <p className="text-muted-foreground">
            {auditPage.total_count} entries · newest first · check the chain with{" "}
            <code className="font-mono">python -m app.cli verify-audit</code>
          </p>
        </div>
        <a href={`/audit/export?${filters}`} className={buttonVariants({ variant: "outline" })}>
          Export CSV
        </a>
      </div>

      <form className="flex flex-wrap items-end gap-3">
        <label className="space-y-1.5">
          <span className="text-sm font-medium">Action</span>
          <input name="action" defaultValue={action} placeholder="e.g. case.view" className={fieldClassName} />
        </label>
        <label className="space-y-1.5">
          <span className="text-sm font-medium">User email</span>
          <input name="actor_email" defaultValue={actorEmail} className={fieldClassName} />
        </label>
        <button type="submit" className={buttonVariants()}>
          Filter
        </button>
      </form>

      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>#</TableHead>
            <TableHead>Time</TableHead>
            <TableHead>User</TableHead>
            <TableHead>Action</TableHead>
            <TableHead>Target</TableHead>
            <TableHead>Outcome</TableHead>
            <TableHead>IP</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {auditPage.items.map((entry) => (
            <TableRow key={entry.seq}>
              <TableCell className="font-mono">{entry.seq}</TableCell>
              <TableCell>{formatUtcTimestamp(entry.occurred_at)}</TableCell>
              <TableCell>{entry.actor_email}</TableCell>
              <TableCell className="font-mono">{entry.action}</TableCell>
              <TableCell>{entry.target_id ?? "—"}</TableCell>
              <TableCell>{entry.outcome}</TableCell>
              <TableCell className="font-mono">{entry.ip ?? "—"}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>

      <div className="flex items-center gap-4 text-sm">
        {page > 1 && <Link href={pageHref(page - 1)}>← Newer</Link>}
        <span className="text-muted-foreground">
          Page {auditPage.page} of {auditPage.total_pages}
        </span>
        {page < auditPage.total_pages && <Link href={pageHref(page + 1)}>Older →</Link>}
      </div>
    </div>
  );
}
```

`frontend/app/audit/export/route.ts`:

```ts
import { NextRequest } from "next/server";
import { API_BASE_URL, auditFilterParams, redirectIfSignedOut } from "@/lib/api";
import { backendAuthHeaders } from "@/lib/session";

export async function GET(request: NextRequest) {
  const filters = auditFilterParams({
    action: request.nextUrl.searchParams.get("action") ?? undefined,
    actorEmail: request.nextUrl.searchParams.get("actor_email") ?? undefined,
  });

  const upstream = await fetch(`${API_BASE_URL}/api/audit/export?${filters}`, {
    headers: await backendAuthHeaders(),
    cache: "no-store",
  });
  await redirectIfSignedOut(upstream);

  if (!upstream.ok) {
    return new Response(await upstream.text(), { status: upstream.status });
  }

  return new Response(upstream.body, {
    status: 200,
    headers: {
      "Content-Type": "text/csv",
      "Content-Disposition": upstream.headers.get("Content-Disposition") ?? "attachment",
    },
  });
}
```

- [ ] **Step 4: Type-check, lint and build**

Run: `cd frontend && npx tsc --noEmit && npm run lint && npm run build`
Expected: no errors. If `PageProps<"/audit">` is unknown to `tsc`, run `npm run build` first; it generates the route types.

- [ ] **Step 5: Commit**

```bash
git add frontend/app/layout.tsx "frontend/app/incidents/[incidentId]/page.tsx" "frontend/app/incidents/[incidentId]/import/page.tsx" frontend/app/audit
git commit -m "Show admins the audit log and hide actions a role cannot use"
```

---

### Task 12: Docker, README and walkthrough

**Files:**
- Modify: `docker-compose.yml`, `.gitignore`, `README.md`, `docs/DEMO_WALKTHROUGH.md`

- [ ] **Step 1: Configure Compose**

Replace the whole of `docker-compose.yml` with:

```yaml
services:
  backend:
    build: ./backend
    # Loopback only: the frontend reaches the backend over the Compose
    # network, and the host can still run the seed script.
    ports:
      - "127.0.0.1:8000:8000"
    environment:
      - DATABASE_URL=sqlite:////app/data/corrected_result_impact_triage.db
      - TOTP_ENCRYPTION_KEY=${TOTP_ENCRYPTION_KEY:?Set TOTP_ENCRYPTION_KEY in .env (see README)}
    volumes:
      - backend_data:/app/data

  frontend:
    build: ./frontend
    ports:
      - "3000:3000"
    environment:
      - API_BASE_URL=http://backend:8000
      - SESSION_COOKIE_SECURE=${SESSION_COOKIE_SECURE:-true}
    depends_on:
      - backend

volumes:
  backend_data:
```

Append `.env` to `.gitignore`.

- [ ] **Step 2: Document setup and operations in the README**

In `README.md`:

1. In `## Status`, add a sentence at the end: Gate 34 adds sign-in with mandatory two-factor authentication, two roles (reviewer, admin) and a hash-chained audit log, see `docs/GATE_34_REPORT.md`.
2. In `### Docker Compose`, before the `docker compose up` command, add:

```markdown
Create a `.env` file next to `docker-compose.yml` with the key that encrypts the two-factor secrets. Keep it safe: without it, nobody can sign in with their existing two-factor setup.

    echo "TOTP_ENCRYPTION_KEY=$(python3 -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')" > .env

The backend runs its database migrations each time it starts. A database from before migrations existed is detected and upgraded in place.

Create the first admin and sign in once at http://localhost:3000: you set up two-factor authentication and choose your own password.

    docker compose exec backend python -m app.cli create-user --email you@lab.example --role admin

To seed the demo incident, get a token for that admin and pass it to the seed script:

    export TRIAGE_API_TOKEN=$(docker compose exec -T backend python -m app.cli issue-token --email you@lab.example)
    python3 scripts/seed_demo_incident.py http://127.0.0.1:8000 potassium_calibration_demo

`SESSION_COOKIE_SECURE=false` in `.env` is only for serving the frontend over plain HTTP on something other than localhost.
```

3. In `### Without Docker (local development)`, change the backend block to:

```bash
# backend
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export TOTP_ENCRYPTION_KEY=$(python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')
python -m app.db.migrate
python -m app.cli create-user --email you@lab.example --role admin
uvicorn app.main:app --reload                # http://127.0.0.1:8000
```

and the frontend line to `SESSION_COOKIE_SECURE=false API_BASE_URL=http://127.0.0.1:8000 npm run dev   # http://127.0.0.1:3000`. Keep the same `TOTP_ENCRYPTION_KEY` between runs.

4. Add a new section `## Users and audit` after the Docker sections:

```markdown
## Users and audit

Everyone signs in with email, password and a code from an authenticator app. Reviewers can read, analyze and export. Admins can also create incidents and rules, import cases and read the audit log (`/audit`).

Operator commands (inside the container, prefix with `docker compose exec backend`):

| Command | Does |
|---|---|
| `python -m app.cli create-user --email … --role reviewer\|admin` | Creates a user and prints a one-time password |
| `python -m app.cli reset-password --email …` | Prints a new one-time password and ends the user's sessions |
| `python -m app.cli reset-mfa --email …` | Clears two-factor setup (lost phone); set up again at next sign-in |
| `python -m app.cli disable-user --email …` | Disables the user and ends their sessions |
| `python -m app.cli issue-token --email …` | Prints a session token for scripts |
| `python -m app.cli verify-audit` | Checks the audit hash chain and prints the latest hash |

Give a one-time password to its owner in person or over another channel than the email address: whoever uses it first sets up the two-factor authentication. Five wrong passwords or codes lock the account for 15 minutes. Sessions end after 30 idle minutes and after 12 hours.

Every sign-in, change, read and denied request is written to the audit log, each entry chained to the previous one by SHA-256. `verify-audit` finds a changed or deleted entry. To also notice entries removed from the end, save the latest hash it prints somewhere off the server, for example in an email to the lab.
```

5. In `## API surface`, add a line saying every route except `/health` and `/api/auth/*` needs `Authorization: Bearer <token>`, and list `/api/auth/login`, `/api/auth/mfa/enroll`, `/api/auth/mfa`, `/api/auth/password`, `/api/auth/logout`, `/api/auth/me`, `/api/audit`, `/api/audit/export`.

- [ ] **Step 3: Add sign-in to the walkthrough setup**

In `docs/DEMO_WALKTHROUGH.md`, under `## Setup (one time)`, add the `.env`, `create-user`, first sign-in and `issue-token` steps from Step 2 before the seed command, and a note that step 12 (import) is only visible to admins.

- [ ] **Step 4: Commit**

```bash
git add docker-compose.yml .gitignore README.md docs/DEMO_WALKTHROUGH.md
git commit -m "Document the sign-in setup and keep the backend off the network"
```

---

### Task 13: End-to-end verification and gate report

**Files:**
- Create: `docs/GATE_34_REPORT.md`

- [ ] **Step 1: Full backend suite**

Run: `cd backend && .venv/bin/python -m pytest -q`
Expected: all pass. Note the count for the report.

- [ ] **Step 2: Frontend checks**

Run: `cd frontend && npx tsc --noEmit && npm run lint && npm run build`
Expected: no errors.

- [ ] **Step 3: Dry run from a clean clone with Docker**

```bash
rm -rf "$TMPDIR/triage-dry-run" && git clone . "$TMPDIR/triage-dry-run" && cd "$TMPDIR/triage-dry-run"
```

Follow the README's Docker section exactly as written: `.env`, `docker compose up --build -d`, `create-user`. Then check:
- `curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8000/api/incidents` prints `401`.
- From another machine on the network (or `nc -z <host LAN IP> 8000`), port 8000 is closed.

Fix any step where the README is wrong, in the real repo, and commit that fix separately.

- [ ] **Step 4: Browser flow with Playwright (MCP)**

Against the dry-run stack at http://localhost:3000:
1. Open `/`. Expected: redirected to `/login`.
2. Sign in with the one-time password. Expected: `/login/mfa` with a QR code and a key.
3. Compute a code from the shown key: `backend/.venv/bin/python -c "import pyotp; print(pyotp.TOTP('<key>').now())"`. Enter it. Expected: `/login/password`.
4. Try a password of 5 characters. Expected: an error message and still on the page. Then a valid one. Expected: the incident list, with the email and role in the header.
5. Seed the demo with `issue-token` as in the README; open the incident. Expected: "Import cases" and "Audit log" visible.
6. Create a reviewer with `create-user --role reviewer`, sign out, sign in as the reviewer through all steps. Expected: no "Import cases" and no "Audit log" link; `/audit` gives 404; `/incidents/<id>/import` gives 404.
7. Sign in as the admin again, open `/audit`. Expected: the reviewer's sign-in, 2FA, password change and reads are listed, with outcome and IP. Filter by the reviewer's email. Export CSV and check that it downloads.
8. Enter 5 wrong passwords for the reviewer. Expected: the 6th attempt with the right password is refused; `/audit` shows `auth.locked`.
9. Record what IP the audit log shows for these requests (see the known limitation below).

Take screenshots of steps 2, 4, 6 and 7 for the report.

- [ ] **Step 5: Verify the chain and prove it detects tampering**

```bash
docker compose exec backend python -m app.cli verify-audit
docker compose exec backend python -c "import sqlite3; c = sqlite3.connect('/app/data/corrected_result_impact_triage.db'); c.execute(\"UPDATE audit_log SET actor_email = 'x' WHERE seq = 3\"); c.commit()"
docker compose exec backend python -m app.cli verify-audit
```

Expected: the first prints `intact`; the second prints `BROKEN at seq 3` and exits with status 2. Then tear down: `docker compose down -v` and remove the dry-run clone.

- [ ] **Step 6: Write the gate report**

`docs/GATE_34_REPORT.md`, following the shape of `docs/GATE_33_REPORT.md`:
1. Result in one paragraph.
2. What was built: the tables and migrations, the flow, roles, CLI, audit coverage.
3. Tests: count before (222) and after; the list of revert checks done in Tasks 2, 3, 6 and 7, and their results.
4. Dry run: the clean-clone Docker steps and anything the README got wrong.
5. Browser flow: the steps from Step 4 with the screenshots.
6. Known limitations, not fixed:
   - The recorded IP is only trustworthy behind a reverse proxy that sets or appends `X-Forwarded-For`. Next.js only fills the header in when the client did not send one.
   - The hash chain detects changes but cannot prevent them, and it cannot detect entries removed from the end unless the latest hash was saved elsewhere.
   - On Postgres the chain would need an explicit lock; the `BEGIN IMMEDIATE` approach is SQLite-only.
   - Five wrong attempts lock an account for 15 minutes, so someone who knows an email can keep that user locked out.
   - Whoever uses a one-time password first sets up the two-factor authentication.
   - The existing results CSV export (`/results/export`) does not defuse spreadsheet formulas, unlike the new audit export. Pre-existing; a follow-up.
7. Final verdict.

- [ ] **Step 7: Commit**

```bash
git add docs/GATE_34_REPORT.md
git commit -m "Report Gate 34: sign-in, roles and the audit log verified end to end"
```

Tag the result after the user has read the report: `git tag gate-34-auth-and-audit`. Do not push without asking.
