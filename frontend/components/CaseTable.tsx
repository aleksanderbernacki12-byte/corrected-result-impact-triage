import Link from "next/link";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { StatusBadge } from "@/components/StatusBadge";
import { resolveCorrectionDomain, roundForDisplay } from "@/lib/correction";
import type { AnalysisResult, HistoricalCase, Incident, MaterialityStatus } from "@/lib/types";

interface CaseTableProps {
  incident: Incident;
  cases: HistoricalCase[];
  resultsByCaseId: Map<string, AnalysisResult>;
  activeStatus?: MaterialityStatus;
}

export function CaseFilterBar({ incidentId, activeStatus }: { incidentId: string; activeStatus?: MaterialityStatus }) {
  const options: { label: string; status?: MaterialityStatus }[] = [
    { label: "All" },
    { label: "Material", status: "MATERIAL" },
    { label: "Immaterial", status: "IMMATERIAL" },
    { label: "Indeterminate", status: "INDETERMINATE" },
    { label: "Non-replayable", status: "NON_REPLAYABLE" },
  ];

  return (
    <div className="flex flex-wrap gap-2">
      {options.map((option) => {
        const isActive = option.status === activeStatus;
        const href = option.status
          ? `/incidents/${incidentId}/cases?status=${option.status}`
          : `/incidents/${incidentId}/cases`;
        return (
          <Link
            key={option.label}
            href={href}
            className={
              "rounded-full border px-3 py-1 text-sm transition-colors " +
              (isActive ? "border-transparent bg-foreground text-background" : "border-input hover:bg-accent")
            }
          >
            {option.label}
          </Link>
        );
      })}
    </div>
  );
}

export function CaseTable({ incident, cases, resultsByCaseId, activeStatus }: CaseTableProps) {
  const visibleCases = activeStatus
    ? cases.filter((c) => resultsByCaseId.get(c.id)?.status === activeStatus)
    : cases;

  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Case ID</TableHead>
          <TableHead>Original result</TableHead>
          <TableHead>Correction domain</TableHead>
          <TableHead>Historical rule</TableHead>
          <TableHead>Historical output</TableHead>
          <TableHead>Materiality status</TableHead>
          <TableHead>Reason</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {visibleCases.map((c) => {
          const result = resultsByCaseId.get(c.id);
          const domain = resolveCorrectionDomain(incident.correction, c.original_value);
          return (
            <TableRow key={c.id}>
              <TableCell className="font-medium">
                <Link href={`/cases/${c.id}`} className="hover:underline">
                  {c.id}
                </Link>
              </TableCell>
              <TableCell className="tabular-nums">
                {c.original_value} {c.unit}
              </TableCell>
              <TableCell className="tabular-nums text-muted-foreground">
                {domain ? `[${roundForDisplay(domain[0])}, ${roundForDisplay(domain[1])}]` : "—"}
              </TableCell>
              <TableCell>{c.historical_rule_id ?? <span className="text-muted-foreground">missing</span>}</TableCell>
              <TableCell>{c.historical_output}</TableCell>
              <TableCell>{result ? <StatusBadge status={result.status} /> : <span className="text-muted-foreground">not analyzed</span>}</TableCell>
              <TableCell className="max-w-xs truncate text-muted-foreground" title={result?.reason}>
                {result?.reason ?? "—"}
              </TableCell>
            </TableRow>
          );
        })}
      </TableBody>
    </Table>
  );
}
