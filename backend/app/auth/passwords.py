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
