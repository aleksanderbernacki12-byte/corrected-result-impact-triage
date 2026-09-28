from enum import StrEnum


class Role(StrEnum):
    REVIEWER = "reviewer"
    ADMIN = "admin"


_RANK = {Role.REVIEWER: 1, Role.ADMIN: 2}


def has_role(user_role: str, minimum_role: Role) -> bool:
    return _RANK[Role(user_role)] >= _RANK[minimum_role]
