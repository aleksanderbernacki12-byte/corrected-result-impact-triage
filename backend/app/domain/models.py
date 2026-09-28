from datetime import datetime, timezone
from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, Field

from app.domain.corrections import Correction
from app.domain.results import MaterialityResult
from app.domain.rules import ConjunctionRule, IntervalRule, ThresholdRule

RuleDefinition = Annotated[Union[ThresholdRule, IntervalRule, ConjunctionRule], Field(discriminator="type")]


class Incident(BaseModel):
    id: str
    name: str
    description: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    status: str = "OPEN"

    analyte: str
    instrument_id: str
    method_id: str | None = None

    affected_start: datetime
    affected_end: datetime

    correction: Correction = Field(discriminator="type")

    source_document: str | None = None
    source_reference: str | None = None


class HistoricalCase(BaseModel):
    id: str
    incident_id: str
    patient_ref: str
    timestamp: datetime

    analyte: str
    original_value: float
    # Set when the lab reported only a limit, e.g. "<2.0": original_value is
    # then the limit, not a measured value.
    censoring: Literal["<", "<=", ">", ">="] | None = None
    unit: str

    instrument_id: str
    method_id: str | None = None

    historical_rule_id: str | None = None
    historical_output: str

    @property
    def reported_value(self) -> float | str:
        """The value as the lab reported it: the number, or e.g. '<2.0'."""
        if self.censoring is None:
            return self.original_value
        return f"{self.censoring}{self.original_value}"


class HistoricalRule(BaseModel):
    id: str
    version: str
    valid_from: datetime
    valid_to: datetime | None = None

    definition: RuleDefinition
    source: str | None = None
    unit: str | None = None


class AnalysisResult(MaterialityResult):
    id: str
    incident_id: str
    case_id: str
    historical_rule_id: str | None
    correction_hash: str
    created_at: datetime


class CaseListPageItem(BaseModel):
    """One row of a paginated Case List: a case joined with its latest
    analysis result, if it has ever been analyzed."""

    case: HistoricalCase
    result: AnalysisResult | None


class CaseListPage(BaseModel):
    """Gate 31 section 1: server-side paginated, server-side filtered,
    latest-result-per-case view of an incident's cases. Never requires the
    client to fetch (or the server to render) the full case population to
    display one page."""

    items: list[CaseListPageItem]
    page: int
    page_size: int
    total_count: int
    filtered_count: int
    total_pages: int


class EvidencePackage(BaseModel):
    """Explainable evidence for one analysis result (PROJECT_CONTEXT.md
    section 11): what the original value was, what the correction says it
    could become, what rule applied historically, and what the engine
    concluded."""

    case_id: str
    incident_id: str

    original: dict[str, float | str]
    correction_domain: dict[str, Any] | None
    historical_rule: dict[str, Any] | None
    historical_output: str

    analysis: dict[str, Any]
    analysis_timestamp: datetime
