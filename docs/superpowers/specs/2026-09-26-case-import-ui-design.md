# Case Import UI — Design

Date: 2026-09-26
Status: approved
Builds on: Gate 33 (`gate-33-import-hardening`), which made `POST /api/incidents/{id}/cases/import` safe for partner data. That endpoint is reachable today only via the API or `scripts/seed_demo_incident.py`.

## Goal

A design partner can upload their own case CSV into an existing incident from the browser and understand every rejected row without a terminal.

## Scope

In scope: importing cases into an **existing** incident.

Out of scope: creating incidents or historical rules in the UI. Both are still set up via API or seed script. Backend changes are also out of scope, because the endpoint and its error format are final as of Gate 33.

## Approach

A **Server Action** forwards the uploaded file to the backend and returns a typed result to a small client form. This follows the existing `runIncidentAnalysis` pattern in `app/actions.ts`, keeps `API_BASE_URL` server-side, and needs no CORS.

Rejected alternatives:
- A route handler proxy with client `fetch` is more code for the same result.
- A direct browser → backend upload needs CORS and exposes the backend.

## Components

- **`app/incidents/[incidentId]/import/page.tsx`** (Server Component) loads the incident (404 if missing), then renders a header, a short format note, and `<CaseImportForm incidentId=…>`.
- **`components/CaseImportForm.tsx`** (Client Component). It has:
  - a file input with `accept=".csv"`, required;
  - a timezone select for "Timestamps without a UTC offset are in …", with the options `Timestamps include a UTC offset` (default, sends no parameter), `Europe/Stockholm`, `Europe/Oslo`, `Europe/Copenhagen`, `Europe/Helsinki`, `Europe/London`, and `UTC`;
  - a submit button, disabled while pending.

  The form uses `useActionState` with `importCases` and renders the result below itself.
- **`app/actions.ts` → `importCases(previousState, formData)`** validates that `incidentId` and a non-empty file are present. It passes an optional `timezone` only if it is one of the listed zones, which is our own allowlist in front of the backend's validation. It then calls `lib/api.ts` and revalidates the incident, cases and dashboard paths on success.
- **`lib/api.ts` → `importCasesCsv(incidentId, file, timezone?)`** posts multipart to `/api/incidents/{id}/cases/import[?timezone=]` and maps the response to a result type:
  - `201` → `{ kind: "imported", count }`
  - `422` / `409` with `detail.errors: string[]` → `{ kind: "rejected", errors }`
  - `404` → `{ kind: "rejected", errors: ["Incident not found"] }`
  - anything else, or a network failure → `{ kind: "failed", message }`
- **`components/ImportResult.tsx`**:
  - `imported`: "Imported N cases.", then a **Run analysis** button that reuses the existing `runIncidentAnalysis` form action with a fixed `showDashboard` flag that redirects to the incident's dashboard afterwards (the import page has no status of its own to update), and a link back to the incident.
  - `rejected`: "Nothing was imported — N problem(s)", then a table with the columns *Line* | *Problem*, parsed from the `Line N: message` prefix. Errors without a prefix, such as "The file is empty", get an empty Line cell.
  - `failed`: a single error alert.
- **Incident page** gets an **Import cases** link-button next to *Run analysis*.
- **`next.config.ts`**: set `experimental.serverActions.bodySizeLimit` to `"10mb"`. The default of 1 MB caps imports at about 12,000 rows, and 50,000 cases is 4.1 MB.

## Data flow

Form submit → `importCases` (server) → backend import → typed result → `ImportResult`. The backend is all-or-nothing, so the UI never has to show a partial import.

## Error handling

All backend errors reach the user as text, and none crash the page. After a rejection the chosen file and timezone are both kept, so the user can resubmit directly. The form submits via `onSubmit` + `startTransition` rather than `action={...}`, because React's automatic post-action form reset also clears a controlled `<select>`, which live testing showed.

## Verification

The frontend has no test runner, and adding one is out of scope. Verification is:
- `tsc --noEmit`, `eslint` and `next build` all pass;
- a live Playwright run against the Docker stack covering:
  1. a valid file → the imported count, then Run analysis updates the dashboard;
  2. a file with several bad rows → the table lists every line, and the case count is unchanged;
  3. a Swedish semicolon/decimal-comma file with local times plus `Europe/Stockholm` → imported with UTC-converted timestamps;
  4. a 50,000-row file (about 4 MB) → accepted, which exercises the body size limit.
