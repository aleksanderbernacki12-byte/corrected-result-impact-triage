import { Card, CardHeader, CardTitle, CardContent } from "@/components/ui/card";
import type { Incident } from "@/lib/types";
import type { IncidentMetrics } from "@/lib/metrics";

function MetricCard({ label, value }: { label: string; value: string | number }) {
  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-sm font-medium text-muted-foreground">{label}</CardTitle>
      </CardHeader>
      <CardContent>
        <p className="text-2xl font-semibold tabular-nums">{value}</p>
      </CardContent>
    </Card>
  );
}

export function IncidentSummary({ incident, metrics }: { incident: Incident; metrics: IncidentMetrics }) {
  const rcrLabel = metrics.reviewCompressionRatio === null ? "—" : `${(metrics.reviewCompressionRatio * 100).toFixed(1)}%`;

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-lg font-semibold">{incident.name}</h2>
        <p className="text-sm text-muted-foreground">{incident.id}</p>
      </div>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
        <MetricCard label="Total affected" value={metrics.total} />
        <MetricCard label="Material" value={metrics.counts.MATERIAL} />
        <MetricCard label="Immaterial" value={metrics.counts.IMMATERIAL} />
        <MetricCard label="Indeterminate" value={metrics.counts.INDETERMINATE} />
        <MetricCard label="Non-replayable" value={metrics.counts.NON_REPLAYABLE} />
        <MetricCard label="Review queue" value={metrics.reviewQueue} />
        <MetricCard label="Review Compression Ratio" value={rcrLabel} />
      </div>
    </div>
  );
}
