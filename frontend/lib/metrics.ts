import type { AnalysisResult, MaterialityStatus } from "@/lib/types";

// PROJECT_CONTEXT.md section 14/25's formulas.
export interface IncidentMetrics {
  total: number;
  counts: Record<MaterialityStatus, number>;
  reviewQueue: number;
  reviewCompressionRatio: number | null; // null when there's nothing to divide by yet
}

// Re-running analysis appends a fresh AnalysisResult per case rather than
// overwriting the old one (audit history, PROJECT_CONTEXT.md section 12), so
// any aggregate view over "current" results must dedupe to the latest result
// per case first - otherwise totals silently inflate on every rerun and
// drift out of sync with per-case views (Gate 30 UI integrity check).
export function latestResultByCaseId(results: AnalysisResult[]): Map<string, AnalysisResult> {
  const map = new Map<string, AnalysisResult>();
  for (const result of results) {
    const existing = map.get(result.case_id);
    if (!existing || Date.parse(result.created_at) > Date.parse(existing.created_at)) {
      map.set(result.case_id, result);
    }
  }
  return map;
}

export function computeIncidentMetrics(results: AnalysisResult[]): IncidentMetrics {
  const counts: Record<MaterialityStatus, number> = {
    MATERIAL: 0,
    IMMATERIAL: 0,
    INDETERMINATE: 0,
    NON_REPLAYABLE: 0,
  };
  const latest = latestResultByCaseId(results);
  for (const result of latest.values()) counts[result.status] += 1;

  const total = latest.size;
  const reviewQueue = counts.MATERIAL + counts.INDETERMINATE + counts.NON_REPLAYABLE;
  const reviewCompressionRatio = total > 0 ? 1 - reviewQueue / total : null;

  return { total, counts, reviewQueue, reviewCompressionRatio };
}
