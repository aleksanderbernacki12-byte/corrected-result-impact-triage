import { notFound } from "next/navigation";
import { getIncident, listCasesForIncident, listResultsForIncident } from "@/lib/api";
import { CaseFilterBar, CaseTable } from "@/components/CaseTable";
import { buttonVariants } from "@/components/ui/button";
import type { AnalysisResult, MaterialityStatus } from "@/lib/types";
import { MATERIALITY_STATUSES } from "@/lib/types";

function latestResultByCaseId(results: AnalysisResult[]): Map<string, AnalysisResult> {
  const map = new Map<string, AnalysisResult>();
  for (const result of results) {
    const existing = map.get(result.case_id);
    if (!existing || result.created_at > existing.created_at) {
      map.set(result.case_id, result);
    }
  }
  return map;
}

export default async function CaseListPage({ params, searchParams }: PageProps<"/incidents/[incidentId]/cases">) {
  const { incidentId } = await params;
  const { status: rawStatus } = await searchParams;
  const status = Array.isArray(rawStatus) ? rawStatus[0] : rawStatus;
  const incident = await getIncident(incidentId);
  if (!incident) notFound();

  const activeStatus = MATERIALITY_STATUSES.includes(status as MaterialityStatus) ? (status as MaterialityStatus) : undefined;

  const [cases, results] = await Promise.all([listCasesForIncident(incidentId), listResultsForIncident(incidentId)]);
  const resultsByCaseId = latestResultByCaseId(results);

  return (
    <div className="space-y-4">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold">Cases</h1>
          <p className="text-muted-foreground">
            {incident.name} · {cases.length} cases
          </p>
        </div>
        <a
          href={`/incidents/${incidentId}/results/export${activeStatus ? `?status=${activeStatus}` : ""}`}
          download
          className={buttonVariants({ variant: "outline" })}
        >
          Export CSV
        </a>
      </div>
      <CaseFilterBar incidentId={incidentId} activeStatus={activeStatus} />
      <div className="overflow-x-auto rounded-md border">
        <CaseTable incident={incident} cases={cases} resultsByCaseId={resultsByCaseId} activeStatus={activeStatus} />
      </div>
    </div>
  );
}
