import type { Correction, HistoricalCase } from "@/lib/types";

// Guards against floating-point artifacts like 5.2 - 0.5 -> 4.699999999999999
// when a subtraction-based correction (relative_interval) is rendered.
export function roundForDisplay(value: number, decimals = 3): number {
  const factor = 10 ** decimals;
  return Math.round(value * factor) / factor;
}

// Mirrors the resolve_domain() methods on backend/app/domain/corrections.py.
// Display-only: the actual materiality decision always comes from the
// backend's AnalysisResult, this is never used to derive a status - only to
// show the admissible corrected range next to a case.
export function resolveCorrectionDomain(correction: Correction, originalValue: number): [number, number] | null {
  switch (correction.type) {
    case "exact":
      return [correction.corrected_value, correction.corrected_value];
    case "interval":
      return [correction.low, correction.high];
    case "relative_interval":
      return [originalValue - correction.subtract_max, originalValue - correction.subtract_min];
    case "categorical":
      return null;
  }
}

// The sign plus the number, e.g. "<2" when the lab only reported a limit. JS drops
// a trailing ".0" that HistoricalCase.reported_value keeps ("<2.0"); same value.
export function formatCaseValue(historicalCase: Pick<HistoricalCase, "original_value" | "censoring">): string {
  return `${historicalCase.censoring ?? ""}${historicalCase.original_value}`;
}

export function describeCorrection(correction: Correction): string {
  switch (correction.type) {
    case "exact":
      return `Exact: corrected value = ${correction.corrected_value}`;
    case "interval":
      return `Interval: corrected value in [${correction.low}, ${correction.high}]`;
    case "relative_interval":
      return `Relative interval: corrected value = original − [${correction.subtract_min}, ${correction.subtract_max}]`;
    case "categorical":
      return `Categorical: corrected category in {${correction.admissible_categories.join(", ")}}`;
  }
}
