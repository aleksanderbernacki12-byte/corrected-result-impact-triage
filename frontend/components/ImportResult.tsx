import Link from "next/link";
import { runIncidentAnalysis } from "@/app/actions";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { CaseImportResult } from "@/lib/types";

// "Line 7: message" -> ["7", "message"]; file-level errors have no line.
function splitLine(error: string): [string, string] {
  const match = /^Line (\d+): (.*)$/.exec(error);
  return match ? [match[1], match[2]] : ["", error];
}

export function ImportResult({ incidentId, result }: { incidentId: string; result: CaseImportResult }) {
  if (result.kind === "imported") {
    return (
      <Alert>
        <AlertTitle>
          Imported {result.count} {result.count === 1 ? "case" : "cases"}.
        </AlertTitle>
        <AlertDescription>
          <p>New cases have no materiality result until analysis runs.</p>
          <div className="mt-3 flex items-center gap-4">
            <form action={runIncidentAnalysis}>
              <input type="hidden" name="incidentId" value={incidentId} />
              <input type="hidden" name="showDashboard" value="true" />
              <Button type="submit">Run analysis</Button>
            </form>
            <Link href={`/incidents/${incidentId}`} className="text-sm text-primary hover:underline">
              Back to incident
            </Link>
          </div>
        </AlertDescription>
      </Alert>
    );
  }

  if (result.kind === "failed") {
    return (
      <Alert variant="destructive">
        <AlertTitle>Import failed</AlertTitle>
        <AlertDescription>{result.message}</AlertDescription>
      </Alert>
    );
  }

  return (
    <div className="space-y-3">
      <Alert variant="destructive">
        <AlertTitle>
          Nothing was imported — {result.errors.length} {result.errors.length === 1 ? "problem" : "problems"}
        </AlertTitle>
        <AlertDescription>Fix the file and upload it again. The import is all-or-nothing.</AlertDescription>
      </Alert>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead className="w-20">Line</TableHead>
            <TableHead>Problem</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {result.errors.map((error, index) => {
            const [line, message] = splitLine(error);
            return (
              <TableRow key={index}>
                <TableCell className="font-mono">{line}</TableCell>
                <TableCell className="whitespace-normal">{message}</TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
    </div>
  );
}
