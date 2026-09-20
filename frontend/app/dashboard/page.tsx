import Link from "next/link";
import { getIncident, listIncidents, listResultsForIncident } from "@/lib/api";
import { computeIncidentMetrics } from "@/lib/metrics";
import { IncidentSummary } from "@/components/IncidentSummary";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";

export default async function DashboardPage({ searchParams }: PageProps<"/dashboard">) {
  const { incident: rawIncidentId } = await searchParams;
  const incidentId = Array.isArray(rawIncidentId) ? rawIncidentId[0] : rawIncidentId;
  const incidents = await listIncidents();

  if (incidents.length === 0) {
    return (
      <Alert>
        <AlertTitle>No incidents yet</AlertTitle>
        <AlertDescription>
          Create an incident via the API (<code>POST /api/incidents</code>) to see its dashboard here.
        </AlertDescription>
      </Alert>
    );
  }

  const selectedId = incidentId ?? incidents[0].id;
  const incident = (await getIncident(selectedId)) ?? incidents[0];
  const results = await listResultsForIncident(incident.id);
  const metrics = computeIncidentMetrics(results);

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-semibold">Dashboard</h1>
        <Link href={`/incidents/${incident.id}`} className="text-sm text-primary hover:underline">
          View incident details →
        </Link>
      </div>

      {incidents.length > 1 && (
        <div className="flex flex-wrap gap-2">
          {incidents.map((option) => (
            <Link
              key={option.id}
              href={`/dashboard?incident=${option.id}`}
              className={
                "rounded-full border px-3 py-1 text-sm transition-colors " +
                (option.id === incident.id ? "border-transparent bg-foreground text-background" : "border-input hover:bg-accent")
              }
            >
              {option.name}
            </Link>
          ))}
        </div>
      )}

      <IncidentSummary incident={incident} metrics={metrics} />
    </div>
  );
}
