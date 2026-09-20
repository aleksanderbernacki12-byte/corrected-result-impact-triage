import type { AnalysisResult, MaterialityStatus } from "@/lib/types";

// PROJECT_CONTEXT.md section 14/25's formulas.
export interface IncidentMetrics {
  total: number;
  counts: Record<MaterialityStatus, number>;
  reviewQueue: number;
  reviewCompressionRatio: number | null; // null when there's nothing to divide by yet
}

export function computeIncidentMetrics(results: AnalysisResult[]): IncidentMetrics {
  const counts: Record<MaterialityStatus, number> = {
    MATERIAL: 0,
    IMMATERIAL: 0,
    INDETERMINATE: 0,
    NON_REPLAYABLE: 0,
  };
  for (const result of results) counts[result.status] += 1;

  const total = results.length;
  const reviewQueue = counts.MATERIAL + counts.INDETERMINATE + counts.NON_REPLAYABLE;
  const reviewCompressionRatio = total > 0 ? 1 - reviewQueue / total : null;

  return { total, counts, reviewQueue, reviewCompressionRatio };
}
