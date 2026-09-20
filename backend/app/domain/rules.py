from typing import Literal

from pydantic import BaseModel, model_validator

_THRESHOLD_OPERATORS = {
    ">": lambda x, threshold: x > threshold,
    ">=": lambda x, threshold: x >= threshold,
    "<": lambda x, threshold: x < threshold,
    "<=": lambda x, threshold: x <= threshold,
}


class ThresholdRule(BaseModel):
    type: Literal["threshold"] = "threshold"
    field: str
    operator: Literal[">", ">=", "<", "<="]
    threshold: float
    true_label: str
    false_label: str

    def label_for(self, x: float) -> str:
        return self.true_label if _THRESHOLD_OPERATORS[self.operator](x, self.threshold) else self.false_label


class IntervalBand(BaseModel):
    label: str
    min: float | None = None
    min_inclusive: bool = True
    max: float | None = None
    max_inclusive: bool = True

    def contains(self, x: float) -> bool:
        if self.min is not None:
            if x < self.min or (x == self.min and not self.min_inclusive):
                return False
        if self.max is not None:
            if x > self.max or (x == self.max and not self.max_inclusive):
                return False
        return True


class IntervalRule(BaseModel):
    type: Literal["interval"] = "interval"
    field: str
    bands: list[IntervalBand]

    @model_validator(mode="after")
    def _validate_bands(self) -> "IntervalRule":
        if not self.bands:
            raise ValueError("IntervalRule requires at least one band")
        if self.bands[0].min is not None:
            raise ValueError("first band must be unbounded below (min=None)")
        if self.bands[-1].max is not None:
            raise ValueError("last band must be unbounded above (max=None)")
        for prev, nxt in zip(self.bands, self.bands[1:]):
            if prev.max is None or nxt.min is None:
                raise ValueError(
                    f"interior bands must have explicit boundaries "
                    f"(between '{prev.label}' and '{nxt.label}')"
                )
            if prev.max != nxt.min:
                raise ValueError(
                    f"bands must be contiguous with no gap: "
                    f"'{prev.label}' ends at {prev.max} but '{nxt.label}' starts at {nxt.min}"
                )
            if prev.max_inclusive == nxt.min_inclusive:
                raise ValueError(
                    f"boundary {prev.max} between '{prev.label}' and '{nxt.label}' "
                    f"must be inclusive on exactly one side"
                )
        return self

    def label_for(self, x: float) -> str | None:
        for band in self.bands:
            if band.contains(x):
                return band.label
        return None


class ConjunctionCondition(BaseModel):
    field: str
    operator: Literal[">", ">=", "<", "<="]
    threshold: float


class ConjunctionRule(BaseModel):
    """PROJECT_CONTEXT.md section 6: e.g. REVIEW if potassium > 5.0 AND
    creatinine > 120. Data model only, deliberately without a `label_for` -
    no multi-field evaluator exists yet, so evaluate_materiality() correctly
    reports INDETERMINATE for cases that reference this rule type rather than
    a false IMMATERIAL (see PROJECT_CONTEXT.md Invariant 1)."""

    type: Literal["conjunction"] = "conjunction"
    conditions: list[ConjunctionCondition]
    true_label: str
    false_label: str
