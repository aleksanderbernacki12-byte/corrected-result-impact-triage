import "server-only";

import type {
  AnalysisResult,
  CaseListPage,
  EvidencePackage,
  HistoricalCase,
  HistoricalRule,
  Incident,
  MaterialityStatus,
} from "@/lib/types";

// Server-only: every call here runs on the Next.js server (Server
// Components / Server Actions), never in the browser, so the backend URL is
// never exposed to the client and no CORS setup is needed on the FastAPI
// side (PROJECT_CONTEXT.md section 8's App Router + Server Components
// default, per the user's own CLAUDE.md).
const API_BASE_URL = process.env.API_BASE_URL ?? "http://127.0.0.1:8000";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
    cache: "no-store",
  });

  if (!response.ok) {
    const detail = await response.text().catch(() => "");
    throw new ApiError(response.status, detail || response.statusText);
  }

  return (await response.json()) as T;
}

async function apiFetchOrNull<T>(path: string, init?: RequestInit): Promise<T | null> {
  try {
    return await apiFetch<T>(path, init);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  }
}

export function listIncidents(): Promise<Incident[]> {
  return apiFetch<Incident[]>("/api/incidents");
}

export function getIncident(incidentId: string): Promise<Incident | null> {
  return apiFetchOrNull<Incident>(`/api/incidents/${encodeURIComponent(incidentId)}`);
}

export function listCasesForIncident(incidentId: string): Promise<HistoricalCase[]> {
  return apiFetch<HistoricalCase[]>(`/api/incidents/${encodeURIComponent(incidentId)}/cases`);
}

export function getCasesPage(
  incidentId: string,
  options: { status?: MaterialityStatus; page?: number; pageSize?: number } = {},
): Promise<CaseListPage> {
  const params = new URLSearchParams();
  if (options.status) params.set("status", options.status);
  params.set("page", String(options.page ?? 1));
  params.set("page_size", String(options.pageSize ?? 50));
  return apiFetch<CaseListPage>(`/api/incidents/${encodeURIComponent(incidentId)}/cases/page?${params.toString()}`);
}

export function getCase(caseId: string): Promise<HistoricalCase | null> {
  return apiFetchOrNull<HistoricalCase>(`/api/cases/${encodeURIComponent(caseId)}`);
}

export function listResultsForIncident(incidentId: string, status?: MaterialityStatus): Promise<AnalysisResult[]> {
  const query = status ? `?status=${status}` : "";
  return apiFetch<AnalysisResult[]>(`/api/incidents/${encodeURIComponent(incidentId)}/results${query}`);
}

export function getCaseResult(caseId: string): Promise<AnalysisResult | null> {
  return apiFetchOrNull<AnalysisResult>(`/api/cases/${encodeURIComponent(caseId)}/result`);
}

export function listResultsForCase(caseId: string): Promise<AnalysisResult[]> {
  return apiFetch<AnalysisResult[]>(`/api/cases/${encodeURIComponent(caseId)}/results`);
}

export function getEvidence(resultId: string): Promise<EvidencePackage | null> {
  return apiFetchOrNull<EvidencePackage>(`/api/results/${encodeURIComponent(resultId)}/evidence`);
}

export function getRule(ruleId: string): Promise<HistoricalRule | null> {
  return apiFetchOrNull<HistoricalRule>(`/api/rules/${encodeURIComponent(ruleId)}`);
}

export function analyzeIncident(incidentId: string): Promise<AnalysisResult[]> {
  return apiFetch<AnalysisResult[]>(`/api/incidents/${encodeURIComponent(incidentId)}/analyze`, { method: "POST" });
}
