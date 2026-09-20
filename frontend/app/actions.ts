"use server";

import { revalidatePath } from "next/cache";
import { analyzeIncident } from "@/lib/api";

export async function runIncidentAnalysis(formData: FormData) {
  const incidentId = formData.get("incidentId");
  if (typeof incidentId !== "string" || !incidentId) {
    throw new Error("Missing incidentId");
  }

  await analyzeIncident(incidentId);

  revalidatePath(`/incidents/${incidentId}`);
  revalidatePath(`/incidents/${incidentId}/cases`);
  revalidatePath("/dashboard");
}
