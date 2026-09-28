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
