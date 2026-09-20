import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { StatusBadge } from "@/components/StatusBadge";
import { EvidencePanel } from "@/components/EvidencePanel";
import { describeRule } from "@/lib/rule";
import { roundForDisplay } from "@/lib/correction";
import type { AnalysisResult, EvidencePackage, HistoricalCase, RuleDefinition } from "@/lib/types";

function formatDomainValue(value: unknown): unknown {
  return typeof value === "number" ? roundForDisplay(value) : Array.isArray(value) ? value.map(formatDomainValue) : value;
}

function Field({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div>
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className="font-medium">{value}</dd>
    </div>
  );
}

interface CaseDetailProps {
  caseRecord: HistoricalCase;
  evidence: EvidencePackage | null;
  auditHistory: AnalysisResult[];
}

export function CaseDetail({ caseRecord, evidence, auditHistory }: CaseDetailProps) {
  const latest = auditHistory[0] ?? null;
  // evidence.historical_rule is a generic dict from the backend (see
  // EvidencePackage in app/domain/models.py) but always has this shape when
  // present - the same RuleDefinition JSON as HistoricalRule.definition.
  const ruleDefinition = evidence?.historical_rule as RuleDefinition | undefined;

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle>Case {caseRecord.id}</CardTitle>
        </CardHeader>
        <CardContent>
          <dl className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <Field label="Original result" value={`${caseRecord.original_value} ${caseRecord.unit}`} />
            <Field
              label="Correction domain"
              value={
                evidence?.correction_domain
                  ? Object.entries(evidence.correction_domain)
                      .map(([field, range]) => `${field}: ${JSON.stringify(formatDomainValue(range))}`)
                      .join(", ")
                  : "—"
              }
            />
            <Field label="Historical output" value={caseRecord.historical_output} />
            <Field
              label="Historical decision semantics"
              value={ruleDefinition ? describeRule(ruleDefinition) : caseRecord.historical_rule_id ? "unavailable" : "missing"}
            />
            <Field label="Timestamp" value={new Date(caseRecord.timestamp).toLocaleString()} />
            <Field label="Instrument / method" value={`${caseRecord.instrument_id} / ${caseRecord.method_id ?? "—"}`} />
          </dl>
        </CardContent>
      </Card>

      {evidence ? (
        <EvidencePanel evidence={evidence} />
      ) : (
        <Card>
          <CardContent className="pt-6 text-muted-foreground">This case has not been analyzed yet.</CardContent>
        </Card>
      )}

      {latest && (
        <Card>
          <CardHeader>
            <CardTitle>Evaluator</CardTitle>
          </CardHeader>
          <CardContent>
            <dl className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <Field label="Evaluator" value={latest.evaluator} />
              <Field label="Version" value={latest.evaluator_version} />
            </dl>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader>
          <CardTitle>Audit history</CardTitle>
        </CardHeader>
        <CardContent>
          {auditHistory.length === 0 ? (
            <p className="text-muted-foreground">No analysis has been run for this case yet.</p>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Analyzed at</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Evaluator</TableHead>
                  <TableHead>Correction hash</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {auditHistory.map((result) => (
                  <TableRow key={result.id}>
                    <TableCell>{new Date(result.created_at).toLocaleString()}</TableCell>
                    <TableCell>
                      <StatusBadge status={result.status} />
                    </TableCell>
                    <TableCell>
                      {result.evaluator} v{result.evaluator_version}
                    </TableCell>
                    <TableCell className="font-mono text-xs text-muted-foreground">
                      {result.correction_hash.slice(0, 12)}…
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
