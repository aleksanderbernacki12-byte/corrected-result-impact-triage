from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class IncidentORM(Base):
    __tablename__ = "incidents"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String)
    description: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String)

    analyte: Mapped[str] = mapped_column(String)
    instrument_id: Mapped[str] = mapped_column(String)
    method_id: Mapped[str | None] = mapped_column(String, nullable=True)

    affected_start: Mapped[datetime] = mapped_column(DateTime)
    affected_end: Mapped[datetime] = mapped_column(DateTime)

    correction: Mapped[dict] = mapped_column(JSON)

    source_document: Mapped[str | None] = mapped_column(String, nullable=True)
    source_reference: Mapped[str | None] = mapped_column(String, nullable=True)


class HistoricalCaseORM(Base):
    __tablename__ = "historical_cases"

    # The lab's own case_id is only unique within one incident.
    id: Mapped[str] = mapped_column(String, primary_key=True)
    incident_id: Mapped[str] = mapped_column(String, primary_key=True, index=True)
    patient_ref: Mapped[str] = mapped_column(String)
    timestamp: Mapped[datetime] = mapped_column(DateTime)

    analyte: Mapped[str] = mapped_column(String)
    original_value: Mapped[float] = mapped_column(Float)
    censoring: Mapped[str | None] = mapped_column(String, nullable=True)
    unit: Mapped[str] = mapped_column(String)

    instrument_id: Mapped[str] = mapped_column(String)
    method_id: Mapped[str | None] = mapped_column(String, nullable=True)

    historical_rule_id: Mapped[str | None] = mapped_column(String, nullable=True)
    historical_output: Mapped[str] = mapped_column(String)


class HistoricalRuleORM(Base):
    __tablename__ = "historical_rules"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    version: Mapped[str] = mapped_column(String)
    valid_from: Mapped[datetime] = mapped_column(DateTime)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    definition: Mapped[dict] = mapped_column(JSON)
    source: Mapped[str | None] = mapped_column(String, nullable=True)
    unit: Mapped[str | None] = mapped_column(String, nullable=True)


class AnalysisResultORM(Base):
    __tablename__ = "analysis_results"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    incident_id: Mapped[str] = mapped_column(String, index=True)
    case_id: Mapped[str] = mapped_column(String, index=True)
    historical_rule_id: Mapped[str | None] = mapped_column(String, nullable=True)
    correction_hash: Mapped[str] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime, index=True)

    status: Mapped[str] = mapped_column(String, index=True)
    reason: Mapped[str] = mapped_column(String)
    witness: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    certificate: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    evaluator: Mapped[str] = mapped_column(String)
    evaluator_version: Mapped[str] = mapped_column(String)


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
