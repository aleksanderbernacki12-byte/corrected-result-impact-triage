import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { StatusBadge } from "@/components/StatusBadge";
import type { EvidencePackage } from "@/lib/types";
import { formatUtcTimestamp } from "@/lib/utils";

function Field({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div>
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className="font-medium">{value}</dd>
    </div>
  );
}

export function EvidencePanel({ evidence }: { evidence: EvidencePackage }) {
  const { analysis } = evidence;
  const rule = evidence.historical_rule as { id?: string; version?: string } | null;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          Materiality result <StatusBadge status={analysis.status} />
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        <dl className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <Field label="Reason" value={analysis.reason} />
          <Field
            label="Witness (MATERIAL: the corrected value that changes the classification)"
            value={analysis.witness ? <code className="text-sm">{JSON.stringify(analysis.witness)}</code> : "—"}
          />
          <Field
            label="Immateriality certificate (IMMATERIAL: proof the classification is invariant)"
            value={analysis.certificate ? <code className="text-sm">{JSON.stringify(analysis.certificate)}</code> : "—"}
          />
          <Field label="Historical rule" value={rule ? `${rule.id} (v${rule.version})` : "—"} />
          <Field label="Evaluator" value={`${analysis.evaluator} v${analysis.evaluator_version}`} />
          <Field label="Analysis timestamp" value={formatUtcTimestamp(evidence.analysis_timestamp)} />
        </dl>
      </CardContent>
    </Card>
  );
}
