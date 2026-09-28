from datetime import UTC, datetime

import pyotp


def code_at(secret: str, now: datetime) -> str:
    return pyotp.TOTP(secret).at(int(now.replace(tzinfo=UTC).timestamp()))
