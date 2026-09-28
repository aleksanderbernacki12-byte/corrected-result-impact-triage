// Mirrors backend/app/domain/models.py and backend/app/domain/results.py.
// Kept intentionally flat (no branded types, no zod) to match the MVP's
// "boring technology" principle (PROJECT_CONTEXT.md section 26) - the
// backend is the source of truth and already validates with Pydantic.

export type MaterialityStatus = "MATERIAL" | "IMMATERIAL" | "INDETERMINATE" | "NON_REPLAYABLE";

export const MATERIALITY_STATUSES: MaterialityStatus[] = [
  "MATERIAL",
  "IMMATERIAL",
  "INDETERMINATE",
  "NON_REPLAYABLE",
];

export type Correction =
  | { type: "exact"; corrected_value: number }
  | { type: "interval"; low: number; high: number }
  | { type: "relative_interval"; subtract_min: number; subtract_max: number }
  | { type: "categorical"; admissible_categories: string[] };

export interface IntervalBand {
  label: string;
  min: number | null;
  min_inclusive: boolean;
  max: number | null;
  max_inclusive: boolean;
}

export type RuleDefinition =
  | { type: "threshold"; field: string; operator: ">" | ">=" | "<" | "<="; threshold: number; true_label: string; false_label: string }
  | { type: "interval"; field: string; bands: IntervalBand[] }
  | {
      type: "conjunction";
      conditions: { field: string; operator: ">" | ">=" | "<" | "<="; threshold: number }[];
      true_label: string;
      false_label: string;
    };

export interface Incident {
  id: string;
  name: string;
  description: string | null;
  created_at: string;
  status: string;

  analyte: string;
  instrument_id: string;
  method_id: string | null;

  affected_start: string;
  affected_end: string;

  correction: Correction;

  source_document: string | null;
  source_reference: string | null;
}

export interface HistoricalCase {
  id: string;
  incident_id: string;
  patient_ref: string;
  timestamp: string;

  analyte: string;
  original_value: number;
  censoring: "<" | "<=" | ">" | ">=" | null;
  unit: string;

  instrument_id: string;
  method_id: string | null;

  historical_rule_id: string | null;
  historical_output: string;
}

export interface HistoricalRule {
  id: string;
  version: string;
  valid_from: string;
  valid_to: string | null;

  definition: RuleDefinition;
  source: string | null;
  unit: string | null;
}

export interface AnalysisResult {
  status: MaterialityStatus;
  reason: string;
  witness: Record<string, number | string> | null;
  certificate: Record<string, unknown> | null;
  evaluator: string;
  evaluator_version: string;

  id: string;
  incident_id: string;
  case_id: string;
  historical_rule_id: string | null;
  correction_hash: string;
  created_at: string;
}

export interface CaseListPageItem {
  case: HistoricalCase;
  result: AnalysisResult | null;
}

export interface CaseListPage {
  items: CaseListPageItem[];
  page: number;
  page_size: number;
  total_count: number;
  filtered_count: number;
  total_pages: number;
}

export const CASE_LIST_PAGE_SIZES = [25, 50, 100] as const;
export type CaseListPageSize = (typeof CASE_LIST_PAGE_SIZES)[number];

export interface EvidencePackage {
  case_id: string;
  incident_id: string;
  original: Record<string, number | string>;
  correction_domain: Record<string, unknown> | null;
  historical_rule: Record<string, unknown> | null;
  historical_output: string;
  analysis: {
    status: MaterialityStatus;
    reason: string;
    witness: Record<string, unknown> | null;
    certificate: Record<string, unknown> | null;
    evaluator: string;
    evaluator_version: string;
  };
  analysis_timestamp: string;
}

export type CaseImportResult =
  | { kind: "imported"; count: number }
  | { kind: "rejected"; errors: string[] }
  | { kind: "failed"; message: string };

export type Role = "reviewer" | "admin";

export interface CurrentUser {
  email: string;
  role: Role;
  mfa_verified: boolean;
  must_change_password: boolean;
  totp_enabled: boolean;
}

export interface LoginResponse {
  token: string;
  next_step: "mfa" | "enroll";
}

export interface Enrollment {
  provisioning_uri: string;
  secret: string;
}

export interface AuditEntry {
  seq: number;
  occurred_at: string;
  actor_user_id: number | null;
  actor_email: string;
  action: string;
  target_type: string | null;
  target_id: string | null;
  outcome: "success" | "denied" | "error";
  ip: string | null;
  details: Record<string, unknown>;
  prev_hash: string;
  hash: string;
}

export interface AuditPage {
  items: AuditEntry[];
  page: number;
  page_size: number;
  total_count: number;
  total_pages: number;
}
