import Link from "next/link";
import { notFound } from "next/navigation";
import { CaseImportForm } from "@/components/CaseImportForm";
import { getIncident } from "@/lib/api";
import { fetchCurrentUser } from "@/lib/auth-api";
import { formatUtcTimestamp } from "@/lib/utils";

export default async function CaseImportPage({ params }: PageProps<"/incidents/[incidentId]/import">) {
  const user = await fetchCurrentUser();
  // The backend refuses a reviewer's import anyway; this avoids showing a form that can only fail.
  if (user?.role !== "admin") notFound();
  const { incidentId } = await params;
  const incident = await getIncident(incidentId);
  if (!incident) notFound();

  return (
    <div className="space-y-6">
      <Link href={`/incidents/${incident.id}`} className="text-sm text-primary hover:underline">
        ← Back to incident
      </Link>
      <div>
        <h1 className="text-2xl font-semibold">Import cases</h1>
        <p className="text-muted-foreground">
          {incident.name} · analyte {incident.analyte} · affected {formatUtcTimestamp(incident.affected_start)} –{" "}
          {formatUtcTimestamp(incident.affected_end)}
        </p>
      </div>
      <div className="max-w-xl space-y-1 text-sm text-muted-foreground">
        <p>
          Columns: case_id, timestamp, analyte, original_value, unit, instrument_id, historical_output, and optionally
          method_id, historical_rule_id, patient_ref. Comma or semicolon separated; decimal commas only in
          semicolon files.
        </p>
        <p>
          Every row must be the incident&apos;s analyte, fall inside its affected period, and carry a plain number (no
          &lt;2.0 or NaN). If any row can&apos;t be imported as-is, nothing is imported and every problem is listed.
        </p>
        <p>A censored value such as &lt;2.0 is imported, and its case is left for manual review.</p>
      </div>
      <CaseImportForm incidentId={incident.id} />
    </div>
  );
}
