import Link from "next/link";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { StatusBadge } from "@/components/StatusBadge";
import { EvidencePanel } from "@/components/EvidencePanel";
import { SafetyNotice } from "@/components/SafetyNotice";
import { describeRule } from "@/lib/rule";
import { formatCaseValue, roundForDisplay } from "@/lib/correction";
import { formatUtcTimestamp } from "@/lib/utils";
import type { AnalysisResult, EvidencePackage, HistoricalCase, RuleDefinition } from "@/lib/types";

function formatDomainRange(range: unknown): string {
  return Array.isArray(range)
    ? `[${range.map((bound) => (typeof bound === "number" ? roundForDisplay(bound) : String(bound))).join(", ")}]`
    : String(range);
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
  // EvidencePackage in app/domain/models.py): {id, version, valid_from,
  // valid_to, unit, source, definition}. The rule's semantics live one
  // level down, under `definition`.
  const historicalRule = evidence?.historical_rule as
    | { id: string; version: string; unit: string | null; definition: RuleDefinition }
    | null
    | undefined;
  const ruleDefinition = historicalRule?.definition;

  return (
    <div className="space-y-6">
      <Link href={`/incidents/${caseRecord.incident_id}/cases`} className="text-sm text-primary hover:underline">
        ← Back to case list
      </Link>
      <Card>
        <CardHeader>
          <CardTitle className="flex flex-wrap items-center gap-2">
            Case {caseRecord.id}
            {latest && <StatusBadge status={latest.status} />}
          </CardTitle>
        </CardHeader>
        <CardContent>
          <dl className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <Field label="Original value" value={formatCaseValue(caseRecord)} />
            <Field label="Unit" value={caseRecord.unit} />
            <Field
              label="Correction domain"
              value={
                evidence?.correction_domain
                  ? // The key is the rule's field, or the incident's analyte when the rule is missing,
                    // so it would name the same analyte two ways across cases.
                    Object.values(evidence.correction_domain)
                      .map((range) => `${formatDomainRange(range)} ${caseRecord.unit}`)
                      .join(", ")
                  : "—"
              }
            />
            <Field
              label="Historical rule"
              value={historicalRule ? `${historicalRule.id} (v${historicalRule.version})` : caseRecord.historical_rule_id ?? "missing"}
            />
            <Field label="Historical output" value={caseRecord.historical_output} />
            <Field
              label="Historical decision semantics"
              value={ruleDefinition ? describeRule(ruleDefinition) : caseRecord.historical_rule_id ? "unavailable" : "missing"}
            />
            <Field label="Timestamp" value={formatUtcTimestamp(caseRecord.timestamp)} />
            <Field label="Instrument / method" value={`${caseRecord.instrument_id} / ${caseRecord.method_id ?? "—"}`} />
          </dl>
        </CardContent>
      </Card>

      <SafetyNotice status={latest?.status} />

      {evidence ? (
        <EvidencePanel evidence={evidence} />
      ) : (
        <Card>
          <CardContent className="pt-6 text-muted-foreground">This case has not been analyzed yet.</CardContent>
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
                    <TableCell>{formatUtcTimestamp(result.created_at)}</TableCell>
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
