"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { analyzeIncident, importCasesCsv } from "@/lib/api";
import { isImportTimezone } from "@/lib/importTimezones";
import type { CaseImportResult } from "@/lib/types";

export async function runIncidentAnalysis(formData: FormData) {
  const incidentId = formData.get("incidentId");
  if (typeof incidentId !== "string" || !incidentId) {
    throw new Error("Missing incidentId");
  }

  await analyzeIncident(incidentId);

  revalidatePath(`/incidents/${incidentId}`);
  revalidatePath(`/incidents/${incidentId}/cases`);
  revalidatePath("/dashboard");

  // The import page has no analysis status of its own to update, so show the
  // new totals. A fixed flag, not a caller-supplied URL: no open redirect.
  if (formData.get("showDashboard") === "true") {
    redirect(`/dashboard?incident=${encodeURIComponent(incidentId)}`);
  }
}

export async function importCases(_previous: CaseImportResult | null, formData: FormData): Promise<CaseImportResult> {
  const incidentId = formData.get("incidentId");
  const file = formData.get("file");
  const timezone = formData.get("timezone");

  if (typeof incidentId !== "string" || !incidentId) {
    return { kind: "failed", message: "Missing incident." };
  }
  if (!(file instanceof File) || file.size === 0) {
    return { kind: "rejected", errors: ["Choose a non-empty CSV file."] };
  }
  // "" is the form's "timestamps include a UTC offset" option.
  if (typeof timezone !== "string" || (timezone !== "" && !isImportTimezone(timezone))) {
    return { kind: "failed", message: "Unsupported timezone." };
  }

  const result = await importCasesCsv(incidentId, file, timezone === "" ? null : timezone);

  if (result.kind === "imported") {
    revalidatePath(`/incidents/${incidentId}`);
    revalidatePath(`/incidents/${incidentId}/cases`);
    revalidatePath("/dashboard");
  }
  return result;
}
