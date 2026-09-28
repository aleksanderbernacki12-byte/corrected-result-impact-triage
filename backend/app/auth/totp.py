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
