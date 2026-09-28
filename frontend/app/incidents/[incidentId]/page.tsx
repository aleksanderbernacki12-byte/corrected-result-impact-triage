import Link from "next/link";
import { notFound } from "next/navigation";
import { getIncident, listCasesForIncident, listResultsForIncident } from "@/lib/api";
import { fetchCurrentUser } from "@/lib/auth-api";
import { describeCorrection } from "@/lib/correction";
import { formatUtcTimestamp } from "@/lib/utils";
import { runIncidentAnalysis } from "@/app/actions";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button, buttonVariants } from "@/components/ui/button";

function Field({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div>
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className="font-medium">{value}</dd>
    </div>
  );
}

export default async function IncidentPage({ params }: PageProps<"/incidents/[incidentId]">) {
  const { incidentId } = await params;
  const incident = await getIncident(incidentId);
  if (!incident) notFound();

  const [cases, results, user] = await Promise.all([
    listCasesForIncident(incidentId),
    listResultsForIncident(incidentId),
    fetchCurrentUser(),
  ]);

  const lastAnalyzedAt = results.reduce<string | null>((latest, r) => {
    return !latest || Date.parse(r.created_at) > Date.parse(latest) ? r.created_at : latest;
  }, null);
  const analysisStatus = lastAnalyzedAt
    ? `Analyzed (${results.length} results, last run ${formatUtcTimestamp(lastAnalyzedAt)})`
    : "Not yet analyzed";

  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold">{incident.name}</h1>
          <p className="text-muted-foreground">{incident.id}</p>
        </div>
        <div className="flex items-center gap-2">
          {user?.role === "admin" && (
            <Link href={`/incidents/${incident.id}/import`} className={buttonVariants({ variant: "outline" })}>
              Import cases
            </Link>
          )}
          <form action={runIncidentAnalysis}>
            <input type="hidden" name="incidentId" value={incident.id} />
            <Button type="submit">Run analysis</Button>
          </form>
        </div>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Incident details</CardTitle>
        </CardHeader>
        <CardContent>
          <dl className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <Field label="Description" value={incident.description ?? "—"} />
            <Field label="Correction domain" value={describeCorrection(incident.correction)} />
            <Field
              label="Affected period"
              value={`${formatUtcTimestamp(incident.affected_start)} – ${formatUtcTimestamp(incident.affected_end)}`}
            />
            <Field label="Instrument" value={incident.instrument_id} />
            <Field label="Method" value={incident.method_id ?? "—"} />
            <Field label="Case count" value={cases.length} />
            <Field label="Analysis status" value={analysisStatus} />
          </dl>
        </CardContent>
      </Card>

      <Link href={`/incidents/${incident.id}/cases`} className="text-primary hover:underline">
        View case list ({cases.length}) →
      </Link>
    </div>
  );
}
