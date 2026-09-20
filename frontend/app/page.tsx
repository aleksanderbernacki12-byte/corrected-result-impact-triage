import Link from "next/link";
import { listIncidents } from "@/lib/api";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";

export default async function Home() {
  const incidents = await listIncidents();

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Corrected Result Impact Triage</h1>
        <p className="text-muted-foreground">Retrospective materiality triage for corrected laboratory results.</p>
      </div>

      {incidents.length === 0 ? (
        <Alert>
          <AlertTitle>No incidents yet</AlertTitle>
          <AlertDescription>
            Create an incident via the API (<code>POST /api/incidents</code>) to get started.
          </AlertDescription>
        </Alert>
      ) : (
        <div className="space-y-3">
          {incidents.map((incident) => (
            <Card key={incident.id}>
              <CardHeader>
                <CardTitle className="text-base">
                  <Link href={`/incidents/${incident.id}`} className="hover:underline">
                    {incident.name}
                  </Link>
                </CardTitle>
              </CardHeader>
              <CardContent className="flex items-center justify-between text-sm text-muted-foreground">
                <span>{incident.id}</span>
                <div className="flex gap-4">
                  <Link href={`/dashboard?incident=${incident.id}`} className="hover:underline">
                    Dashboard
                  </Link>
                  <Link href={`/incidents/${incident.id}/cases`} className="hover:underline">
                    Cases
                  </Link>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
