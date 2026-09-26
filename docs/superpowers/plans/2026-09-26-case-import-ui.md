# Case Import UI Implementation Plan

> **Executed 2026-09-26.** Two deviations found during Task 7's live run and fixed in follow-up commits: the form submits via `onSubmit` + `startTransition` (a controlled select was still reset by React's post-action form reset), and *Run analysis* on the import page redirects to the dashboard (it otherwise gave no visible feedback).

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let a user upload a case CSV into an existing incident from the browser and see every rejected row, without a terminal.

**Architecture:** A Server Action (`importCases`) forwards the uploaded file to the existing backend endpoint `POST /api/incidents/{id}/cases/import[?timezone=]` and returns a typed `CaseImportResult`. A small client form (`useActionState`) renders that result as a success message plus *Run analysis*, or as a Line/Problem table. No backend changes. Spec: `docs/superpowers/specs/2026-09-26-case-import-ui-design.md`.

**Tech Stack:** Next.js 16 App Router (Server Components, Server Actions), React 19 `useActionState`, Tailwind v4, the shadcn-on-Base-UI components in `frontend/components/ui/`.

**Testing note:** the frontend has no test runner, and adding one is out of scope per the spec. Each task is verified with `npx tsc --noEmit` and `npx eslint .`. Task 7 does the behavioral verification live with Playwright against the Docker stack. The backend endpoint's behavior is already covered by `backend/tests/api/test_gate33_import.py`.

**Conventions (read before starting):**
- `frontend/AGENTS.md`: this Next.js version differs from older ones. Check `node_modules/next/dist/docs/` before using an API you're unsure of.
- `@base-ui/react` buttons have no `asChild`. For a link styled as a button, put `buttonVariants(...)` on a `<Link>`, as `app/incidents/[incidentId]/cases/page.tsx:48` does.
- All commands run from `corrected-result-impact-triage/frontend` unless stated otherwise.

---

## File map

| File | Responsibility |
|---|---|
| `frontend/next.config.ts` (modify) | Raise the Server Action body limit so large CSVs fit |
| `frontend/lib/importTimezones.ts` (create) | The timezone allowlist, shared by the form (options) and the action (validation) |
| `frontend/lib/types.ts` (modify) | `CaseImportResult` union |
| `frontend/lib/api.ts` (modify) | `importCasesCsv()`, the multipart POST, mapped to `CaseImportResult` |
| `frontend/app/actions.ts` (modify) | `importCases()` Server Action |
| `frontend/components/ImportResult.tsx` (create) | Renders a `CaseImportResult` |
| `frontend/components/CaseImportForm.tsx` (create) | Client form: file, timezone, submit, result |
| `frontend/app/incidents/[incidentId]/import/page.tsx` (create) | The import page |
| `frontend/app/incidents/[incidentId]/page.tsx` (modify) | "Import cases" link next to *Run analysis* |
| `README.md` (modify) | Mention the UI route |

---

### Task 1: Raise the Server Action body limit

**Files:**
- Modify: `frontend/next.config.ts`

The default is 1 MB (`node_modules/next/dist/docs/01-app/03-api-reference/05-config/01-next-config-js/serverActions.md`), which is about 12,000 rows. A 50,000-case file is about 4.1 MB.

- [ ] **Step 1: Replace the config**

```ts
import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "standalone",
  experimental: {
    serverActions: {
      // Case CSV uploads go through a Server Action; the 1 MB default caps
      // an import at ~12,000 rows, a 50,000-case incident is ~4 MB.
      bodySizeLimit: "10mb",
    },
  },
};

export default nextConfig;
```

- [ ] **Step 2: Typecheck**

Run: `npx tsc --noEmit`
Expected: no output, exit 0.

- [ ] **Step 3: Commit**

```bash
git add frontend/next.config.ts
git commit -m "Allow case CSV uploads up to 10 MB through Server Actions"
```

---

### Task 2: Result type, timezone allowlist, API call

**Files:**
- Create: `frontend/lib/importTimezones.ts`
- Modify: `frontend/lib/types.ts` (append at end)
- Modify: `frontend/lib/api.ts` (add import, append function)

- [ ] **Step 1: Create the allowlist**

`frontend/lib/importTimezones.ts`:

```ts
// Zones offered for CSV timestamps that carry no UTC offset. The backend
// accepts any IANA zone; this list is what the form offers and what the
// Server Action lets through.
export const IMPORT_TIMEZONES = [
  "Europe/Stockholm",
  "Europe/Oslo",
  "Europe/Copenhagen",
  "Europe/Helsinki",
  "Europe/London",
  "UTC",
] as const;

export type ImportTimezone = (typeof IMPORT_TIMEZONES)[number];

export function isImportTimezone(value: string): value is ImportTimezone {
  return (IMPORT_TIMEZONES as readonly string[]).includes(value);
}
```

- [ ] **Step 2: Add the result type**

Append to `frontend/lib/types.ts`:

```ts
export type CaseImportResult =
  | { kind: "imported"; count: number }
  | { kind: "rejected"; errors: string[] }
  | { kind: "failed"; message: string };
```

- [ ] **Step 3: Add `importCasesCsv` to `frontend/lib/api.ts`**

Add `CaseImportResult` to the existing `import type { ... } from "@/lib/types";` list, and add `import type { ImportTimezone } from "@/lib/importTimezones";` below it. Append:

```ts
// Not built on apiFetch: that forces a JSON Content-Type (a multipart body
// needs fetch to set its own boundary) and throws on 4xx, while here a 422 /
// 409 is an expected answer whose error list is the whole point.
export async function importCasesCsv(
  incidentId: string,
  file: File,
  timezone: ImportTimezone | null,
): Promise<CaseImportResult> {
  const body = new FormData();
  body.append("file", file, file.name);
  const query = timezone ? `?timezone=${encodeURIComponent(timezone)}` : "";

  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}/api/incidents/${encodeURIComponent(incidentId)}/cases/import${query}`, {
      method: "POST",
      body,
      cache: "no-store",
    });
  } catch {
    return { kind: "failed", message: "Could not reach the analysis service. Try again in a moment." };
  }

  if (response.status === 201) {
    const cases = (await response.json()) as HistoricalCase[];
    return { kind: "imported", count: cases.length };
  }
  if (response.status === 404) {
    return { kind: "rejected", errors: ["Incident not found"] };
  }
  if (response.status === 422 || response.status === 409) {
    const payload = (await response.json().catch(() => null)) as { detail?: { errors?: unknown } } | null;
    const errors = payload?.detail?.errors;
    if (Array.isArray(errors) && errors.every((error) => typeof error === "string")) {
      return { kind: "rejected", errors };
    }
  }
  return { kind: "failed", message: `Import failed (HTTP ${response.status}).` };
}
```

- [ ] **Step 4: Typecheck and lint**

Run: `npx tsc --noEmit && npx eslint .`
Expected: no output, exit 0.

- [ ] **Step 5: Commit**

```bash
git add frontend/lib/importTimezones.ts frontend/lib/types.ts frontend/lib/api.ts
git commit -m "Add a typed client for the case CSV import endpoint"
```

---

### Task 3: `importCases` Server Action

**Files:**
- Modify: `frontend/app/actions.ts`

- [ ] **Step 1: Add the action**

Change the imports at the top of `frontend/app/actions.ts` to:

```ts
import { revalidatePath } from "next/cache";
import { analyzeIncident, importCasesCsv } from "@/lib/api";
import { isImportTimezone } from "@/lib/importTimezones";
import type { CaseImportResult } from "@/lib/types";
```

Append:

```ts
export async function importCases(_previous: CaseImportResult | null, formData: FormData): Promise<CaseImportResult> {
  const incidentId = formData.get("incidentId");
  const file = formData.get("file");
  const timezone = formData.get("timezone");

  if (typeof incidentId !== "string" || !incidentId) {
    return { kind: "failed", message: "Missing incident." };
  }
  if (!(file instanceof File) || file.size === 0) {
    return { kind: "rejected", errors: ["Choose a non-empty CSV file."] };
  }
  // "" is the form's "timestamps include a UTC offset" option.
  if (typeof timezone !== "string" || (timezone !== "" && !isImportTimezone(timezone))) {
    return { kind: "failed", message: "Unsupported timezone." };
  }

  const result = await importCasesCsv(incidentId, file, timezone === "" ? null : timezone);

  if (result.kind === "imported") {
    revalidatePath(`/incidents/${incidentId}`);
    revalidatePath(`/incidents/${incidentId}/cases`);
    revalidatePath("/dashboard");
  }
  return result;
}
```

- [ ] **Step 2: Typecheck and lint**

Run: `npx tsc --noEmit && npx eslint .`
Expected: no output, exit 0.

- [ ] **Step 3: Commit**

```bash
git add frontend/app/actions.ts
git commit -m "Add a Server Action that imports a case CSV into an incident"
```

---

### Task 4: `ImportResult` component

**Files:**
- Create: `frontend/components/ImportResult.tsx`

A plain component with no client hooks, rendered inside the client form. It uses the existing `runIncidentAnalysis` action for the button.

- [ ] **Step 1: Create the component**

```tsx
import Link from "next/link";
import { runIncidentAnalysis } from "@/app/actions";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { CaseImportResult } from "@/lib/types";

// "Line 7: message" -> ["7", "message"]; file-level errors have no line.
function splitLine(error: string): [string, string] {
  const match = /^Line (\d+): (.*)$/s.exec(error);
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
```

- [ ] **Step 2: Typecheck and lint**

Run: `npx tsc --noEmit && npx eslint .`
Expected: no output, exit 0.

- [ ] **Step 3: Commit**

```bash
git add frontend/components/ImportResult.tsx
git commit -m "Render case import results as a count or a line-by-line error table"
```

---

### Task 5: `CaseImportForm` client component

**Files:**
- Create: `frontend/components/CaseImportForm.tsx`

A native `<select>` is used on purpose. It posts through `FormData` with no extra wiring, while the Base UI Select in `components/ui/select.tsx` is a custom popup.

- [ ] **Step 1: Create the component**

```tsx
"use client";

import { useActionState, useState } from "react";
import { importCases } from "@/app/actions";
import { ImportResult } from "@/components/ImportResult";
import { Button } from "@/components/ui/button";
import { IMPORT_TIMEZONES } from "@/lib/importTimezones";

const fieldClassName =
  "block w-full rounded-lg border border-input bg-transparent px-2.5 py-2 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50";

export function CaseImportForm({ incidentId }: { incidentId: string }) {
  const [result, formAction, isPending] = useActionState(importCases, null);
  // Controlled: React resets uncontrolled fields after a form action, which
  // would drop the chosen zone on every rejected upload. (The file input
  // can't be restored by any means - browsers forbid it.)
  const [timezone, setTimezone] = useState("");

  return (
    <div className="space-y-6">
      <form action={formAction} className="max-w-xl space-y-4">
        <input type="hidden" name="incidentId" value={incidentId} />
        <label className="block space-y-1.5">
          <span className="text-sm font-medium">Case CSV</span>
          <input type="file" name="file" accept=".csv,text/csv" required className={fieldClassName} />
        </label>
        <label className="block space-y-1.5">
          <span className="text-sm font-medium">Timestamps without a UTC offset are in</span>
          <select
            name="timezone"
            value={timezone}
            onChange={(event) => setTimezone(event.target.value)}
            className={fieldClassName}
          >
            <option value="">— Timestamps include a UTC offset —</option>
            {IMPORT_TIMEZONES.map((zone) => (
              <option key={zone} value={zone}>
                {zone}
              </option>
            ))}
          </select>
        </label>
        <Button type="submit" disabled={isPending}>
          {isPending ? "Importing…" : "Import cases"}
        </Button>
      </form>
      {result && <ImportResult incidentId={incidentId} result={result} />}
    </div>
  );
}
```

- [ ] **Step 2: Typecheck and lint**

Run: `npx tsc --noEmit && npx eslint .`
Expected: no output, exit 0.

- [ ] **Step 3: Commit**

```bash
git add frontend/components/CaseImportForm.tsx
git commit -m "Add the case CSV upload form"
```

---

### Task 6: Import page and entry point

**Files:**
- Create: `frontend/app/incidents/[incidentId]/import/page.tsx`
- Modify: `frontend/app/incidents/[incidentId]/page.tsx` (header block with the *Run analysis* form, around line 34-43)

- [ ] **Step 1: Create the page**

```tsx
import Link from "next/link";
import { notFound } from "next/navigation";
import { CaseImportForm } from "@/components/CaseImportForm";
import { getIncident } from "@/lib/api";
import { formatUtcTimestamp } from "@/lib/utils";

export default async function CaseImportPage({ params }: PageProps<"/incidents/[incidentId]/import">) {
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
      </div>
      <CaseImportForm incidentId={incident.id} />
    </div>
  );
}
```

- [ ] **Step 2: Add the entry point on the incident page**

In `frontend/app/incidents/[incidentId]/page.tsx`, add the import:

```tsx
import { Button, buttonVariants } from "@/components/ui/button";
```

This replaces the existing `import { Button } from "@/components/ui/button";`. Then replace the header's `<form action={runIncidentAnalysis}>…</form>` block with:

```tsx
        <div className="flex items-center gap-2">
          <Link href={`/incidents/${incident.id}/import`} className={buttonVariants({ variant: "outline" })}>
            Import cases
          </Link>
          <form action={runIncidentAnalysis}>
            <input type="hidden" name="incidentId" value={incident.id} />
            <Button type="submit">Run analysis</Button>
          </form>
        </div>
```

- [ ] **Step 3: Build, then typecheck and lint**

`PageProps<"/incidents/[incidentId]/import">` is a generated route type, so it only exists after Next has seen the new route. Build first:

Run: `npm run build && npx tsc --noEmit && npx eslint .`
Expected: build lists the route `/incidents/[incidentId]/import` and exits 0; tsc/eslint silent.

- [ ] **Step 4: Commit**

```bash
git add "frontend/app/incidents/[incidentId]/import/page.tsx" "frontend/app/incidents/[incidentId]/page.tsx"
git commit -m "Add the case import page and link it from the incident page"
```

---

### Task 7: Live verification and README

**Files:**
- Modify: `README.md` ("Case CSV import" section)

- [ ] **Step 1: Rebuild and seed the Docker stack** (from `corrected-result-impact-triage/`)

```bash
docker compose -p crit-demo down -v && docker compose -p crit-demo up --build -d
python3 scripts/seed_demo_incident.py http://127.0.0.1:8000 potassium_calibration_demo
```

Expected: `Done. Open http://127.0.0.1:3000/incidents/POTASSIUM-CALIBRATION-DEMO`.

- [ ] **Step 2: Create the four test files** (in the scratchpad, not the repo)

The demo incident covers 2026-02-01T00:00Z – 2026-02-04T00:00Z, analyte `K`, rule `RULE-K-DEMO-V3` (mmol/L).

- `good.csv`: header plus `UI-1,2026-02-02T10:00:00Z,K,6.27,mmol/L,ANALYZER-DEMO-7,METHOD-K-01,RULE-K-DEMO-V3,CRITICAL`
- `bad.csv`: header plus three bad rows: value `NaN`, analyte `Na`, and timestamp `2026-02-02 10:30` with no offset.
- `swedish.csv`: semicolon-delimited with `UI-SE-1;2026-02-02 10:30;K;6,27;mmol/l;ANALYZER-DEMO-7;METHOD-K-01;RULE-K-DEMO-V3;CRITICAL`
- `large.csv`: 50,000 rows `L00001…L50000` inside the window, values 3.0–7.0 labelled with the demo rule's bands, generated with a short Python loop.

- [ ] **Step 3: Drive the UI with Playwright**

For each file, open `http://127.0.0.1:3000/incidents/POTASSIUM-CALIBRATION-DEMO/import`, set the file input, choose the timezone and submit. Expected:

1. `good.csv`, no timezone: "Imported 1 case." Clicking **Run analysis** makes the dashboard show Total affected 1001.
2. `bad.csv` with `Europe/Stockholm` selected: "Nothing was imported — 2 problems" (the NaN and analyte rows; the offset-less row is valid with a zone), the table shows Lines 2 and 3, the select still shows `Europe/Stockholm` after the rejection, and the incident's case count is unchanged. Then resubmit `bad.csv` with no timezone: 3 problems, Lines 2/3/4.
3. `swedish.csv` with `Europe/Stockholm`: "Imported 1 case." `GET /api/cases/UI-SE-1` shows `"timestamp":"2026-02-02T09:30:00Z"` and `"original_value":6.27`.
4. `large.csv`, no timezone: "Imported 50000 cases." This proves the 10 MB body limit is in effect.

Also check `browser_console_messages` level `error` after each run. Expected: none.

- [ ] **Step 4: Document the route**

In `README.md`, in the "Case CSV import" section, add as the first paragraph:

```markdown
In the UI: open an incident and click **Import cases**
(`/incidents/{id}/import`) — choose the CSV and, if its timestamps carry no
UTC offset, the timezone they were recorded in. Rejected files show every
problem as a Line / Problem table.
```

- [ ] **Step 5: Reset the demo stack and commit**

```bash
docker compose -p crit-demo down -v && docker compose -p crit-demo up -d
python3 scripts/seed_demo_incident.py http://127.0.0.1:8000 potassium_calibration_demo
git add README.md
git commit -m "Document the case import page"
```
