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
