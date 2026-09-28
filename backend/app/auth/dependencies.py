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
