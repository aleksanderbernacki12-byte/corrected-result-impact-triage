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
