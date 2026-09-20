from typing import Literal

from pydantic import BaseModel, model_validator


class ExactCorrection(BaseModel):
    type: Literal["exact"] = "exact"
    corrected_value: float

    def resolve_domain(self, original_value: float) -> tuple[float, float]:
        return (self.corrected_value, self.corrected_value)


class IntervalCorrection(BaseModel):
    type: Literal["interval"] = "interval"
    low: float
    high: float

    @model_validator(mode="after")
    def _check_bounds(self) -> "IntervalCorrection":
        if self.low > self.high:
            raise ValueError("low must be <= high")
        return self

    def resolve_domain(self, original_value: float) -> tuple[float, float]:
        return (self.low, self.high)


class RelativeIntervalCorrection(BaseModel):
    type: Literal["relative_interval"] = "relative_interval"
    subtract_min: float
    subtract_max: float

    @model_validator(mode="after")
    def _check_bounds(self) -> "RelativeIntervalCorrection":
        if self.subtract_min > self.subtract_max:
            raise ValueError("subtract_min must be <= subtract_max")
        return self

    def resolve_domain(self, original_value: float) -> tuple[float, float]:
        return (original_value - self.subtract_max, original_value - self.subtract_min)


class CategoricalCorrection(BaseModel):
    type: Literal["categorical"] = "categorical"
    admissible_categories: set[str]


Correction = ExactCorrection | IntervalCorrection | RelativeIntervalCorrection | CategoricalCorrection
