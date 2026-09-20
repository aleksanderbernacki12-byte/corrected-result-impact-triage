from typing import Any

from pydantic import BaseModel

from app.domain.enums import MaterialityStatus


class MaterialityResult(BaseModel):
    status: MaterialityStatus
    reason: str
    witness: dict[str, Any] | None = None
    certificate: dict[str, Any] | None = None
    evaluator: str
    evaluator_version: str
