# Corrected Result Impact Triage

Retrospective materiality triage for corrected laboratory results. See
[`PROJECT_CONTEXT.md`](./PROJECT_CONTEXT.md) for the full specification.

## Status: Gate 33 (import hardening) complete, case import page added

Implemented: the deterministic materiality engine (Phase 1), the
incident-level entities and bulk-analysis service (Phase 2), the
SQLite-backed persistence layer and FastAPI MVP routes (Phase 3), the
generated 600-row synthetic potassium incident (Phase 4), the Next.js
frontend covering all four required screens (Phase 5), CSV result export
(Phase 6), and Docker Compose (section 24) — all six phases, tagged
`gate-30-ready-for-external-demo` after an adversarial validation pass (see
[`docs/GATE_30_REPORT.md`](./docs/GATE_30_REPORT.md)). Gate 31 then added
server-side Case List pagination, a polished 1,000-case canonical demo
dataset, and visible safety language (see
[`docs/GATE_31_REPORT.md`](./docs/GATE_31_REPORT.md) and
[`docs/DEMO_WALKTHROUGH.md`](./docs/DEMO_WALKTHROUGH.md) for a guided,
no-developer-assistance-needed tour). Gate 32 fixed a timezone path to a
false `IMMATERIAL` and made the CSV export reviewable on its own; Gate 33
hardened the case import against real laboratory-system exports (see
[`docs/GATE_33_REPORT.md`](./docs/GATE_33_REPORT.md)). After Gate 33, a case
import page (`/incidents/{id}/import`) lets a partner upload their CSV from
the browser and see any row errors as a table.

## Running the full stack

### Docker Compose

```bash
docker compose up --build      # http://127.0.0.1:3000 (frontend), http://127.0.0.1:8000 (backend)
python3 scripts/seed_demo_incident.py http://127.0.0.1:8000 potassium_calibration_demo
```

`scripts/seed_demo_incident.py` posts a dataset directory's three files to a
running backend (`incident.json` to `/api/incidents`, every entry of
`historical_rules.json` to `/api/rules`, the one `*.csv` file to the import
endpoint) and triggers `/api/incidents/{id}/analyze`, so section 24 steps
4-5 are one command instead of four hand-typed `curl`s. The dataset
directory argument is optional and defaults to `sample_data/`'s root (the
original 600-case Phase 4 dataset); pass `potassium_calibration_demo` for
the Gate 31 canonical 1,000-case demo used in
[`docs/DEMO_WALKTHROUGH.md`](./docs/DEMO_WALKTHROUGH.md).

The backend's SQLite file lives in a named Docker volume
(`backend_data`), so data survives `docker compose down` (without `-v`) and
container restarts.

### Without Docker (local development)

```bash
# backend
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload                # http://127.0.0.1:8000

# frontend (separate shell)
cd frontend
npm install
API_BASE_URL=http://127.0.0.1:8000 npm run dev   # http://127.0.0.1:3000
```

Then seed with `python3 scripts/seed_demo_incident.py` as above.

By default the API stores data in `backend/corrected_result_impact_triage.db`
(SQLite). Set `DATABASE_URL` to point at Postgres or elsewhere.

## API surface (Phase 3, extended in Phase 5)

```text
POST   /api/incidents
GET    /api/incidents
GET    /api/incidents/{id}

POST   /api/rules
GET    /api/rules
GET    /api/rules/{id}

POST   /api/incidents/{id}/cases/import     # multipart CSV upload, optional ?timezone=Europe/Stockholm
GET    /api/incidents/{id}/cases            # list cases for an incident (unpaginated)
GET    /api/incidents/{id}/cases/page       # paginated + server-filtered, latest result per case (Gate 31)
GET    /api/incidents/{id}/cases/{case_id}  # a single case

POST   /api/incidents/{id}/analyze          # bulk analysis, persists AnalysisResult rows
POST   /api/incidents/{id}/cases/{case_id}/analyze   # single-case analysis

GET    /api/incidents/{id}/results?status=MATERIAL
GET    /api/incidents/{id}/cases/{case_id}/result    # latest result for one case
GET    /api/incidents/{id}/cases/{case_id}/results   # full audit history for one case
GET    /api/results/{id}/evidence           # full evidence package
GET    /api/incidents/{id}/results/export   # CSV download, optional ?status filter
```

The three GET routes and the per-case `/results` route were added during
Phase 5 because the frontend's Case list and Case detail screens (section 14)
had no way to fetch that data otherwise.

A `case_id` is the laboratory's own identifier and only has to be unique
within one incident, so every per-case route sits under its incident. Two
incidents can both contain `P0001`; importing a `case_id` that already exists
in the same incident is a `409`. Databases created before this change used a
global case key and have no migration: delete the SQLite file (or run
`docker compose down -v`) and seed again.

### Case CSV import

In the UI: open an incident and click **Import cases**
(`/incidents/{id}/import`) — choose the CSV and, if its timestamps carry no
UTC offset, the timezone they were recorded in. Rejected files show every
problem as a Line / Problem table.

The import is all-or-nothing: if any row can't be taken as-is, nothing is
stored and the response (`422`, or `409` for case ids that already exist) is
`{"detail": {"errors": ["Line 7: ...", ...]}}` listing every problem at once.

- **Delimiter / encoding:** comma or semicolon; UTF-8 (with or without BOM)
  or Windows-1252. Decimal commas (`6,27`) are accepted only in
  semicolon-delimited files, where a comma can't be a thousands separator.
- **Timestamps:** ISO 8601. A timestamp without a UTC offset is rejected
  unless the upload passes `?timezone=<IANA zone>` saying whose wall clock it
  is; wall-clock times inside a daylight-saving transition are then rejected
  rather than guessed. Every case must fall inside the incident's affected
  period.
- **Values:** plain decimal numbers only - no `NaN`/`inf`, and no censored
  values such as `<2.0`, which can't be replayed as an exact value.
- **Analyte** must match the incident's (case-insensitive). Surrounding
  whitespace is stripped from every cell.
- Case ids are unique within an incident: importing the same ids into the
  same incident again is a `409`, but two incidents can both have a `P0001`.

Numeric historical rules (`interval`, `threshold`) need a `unit`: without
one, analysis can't confirm the case is in the same unit as the bands and
returns `NON_REPLAYABLE`.

## Layout

```text
docker-compose.yml   # backend + frontend services; SQLite replaces the "database" service (section 8)

docs/
  GATE_30_REPORT.md       # adversarial validation: false-IMMATERIAL paths found + fixed
  GATE_31_REPORT.md       # pagination, scale re-test, canonical demo, evidence/safety hardening
  DEMO_WALKTHROUGH.md     # guided tour of the canonical demo, no developer assistance needed

scripts/
  seed_demo_incident.py   # posts a sample_data/ dataset dir to a running backend and triggers analysis

backend/
  app/
    domain/        # CorrectionDomain, DecisionRule, MaterialityResult, EvidencePackage,
                    # CaseListPage(Item), and the Incident/HistoricalCase/HistoricalRule/AnalysisResult entities
    engine/         # evaluate_materiality() and the per-rule-type evaluators
    services/       # analyze_incident(), incident/rule/case persistence + pagination, CSV import, evidence
    db/             # SQLAlchemy ORM models + session
    api/            # FastAPI routers (incidents, rules, cases, analysis)
    main.py         # FastAPI app wiring
  scripts/
    generate_potassium_incident.py          # builds the original 600-case Phase 4 dataset
    generate_potassium_calibration_demo.py  # builds the Gate 31 canonical 1,000-case demo dataset
    generate_gate30_incidents.py            # builds the six Gate 30 adversarial synthetic incidents
  tests/            # pytest suite: engine, services, API, pagination, and adversarial/property tests
  Dockerfile        # python:3.12-slim, installs requirements.txt, runs uvicorn

sample_data/
  incident.json, historical_rules.json, potassium_incident.csv   # Phase 4: 600-case dataset
  potassium_calibration_demo/   # Gate 31: the canonical 1,000-case demo dataset
  gate30/                       # Gate 30: six adversarial synthetic incidents (A-F)

frontend/
  app/
    page.tsx                         # incident list (landing page)
    dashboard/page.tsx                # Dashboard screen: metrics + Review Compression Ratio
    incidents/[incidentId]/page.tsx   # Incident page screen
    incidents/[incidentId]/cases/     # Case list screen: server-side paginated + filtered (Gate 31)
    cases/[caseId]/page.tsx           # Case detail screen: evidence + audit history
    incidents/[incidentId]/results/export/route.ts   # proxies the backend's CSV export
    actions.ts                        # Server Action: POST /analyze without exposing the API to the client
  components/
    IncidentSummary.tsx, CaseTable.tsx, CasePagination.tsx, CaseDetail.tsx,
    EvidencePanel.tsx, StatusBadge.tsx, SafetyNotice.tsx
  lib/
    api.ts       # server-only fetch client (never runs in the browser, no CORS needed)
    types.ts      # TypeScript mirror of the backend's Pydantic domain models
    metrics.ts    # Review Compression Ratio / review queue + latest-result-per-case dedup
    correction.ts # display-only correction-domain math + float rounding for presentation
    rule.ts       # human-readable rule descriptions
  Dockerfile       # multi-stage: npm ci -> next build (output: "standalone") -> node server.js
  next.config.ts   # output: "standalone", needed for the Dockerfile's minimal runtime image
```

## Architecture notes

**No separate `schemas/` layer.** `PROJECT_CONTEXT.md` section 9 suggests a
`schemas/` package with its own request/response models, separate from
`domain/`. The domain models are already Pydantic and match the documented
request/response JSON shapes exactly, so this MVP has FastAPI use them
directly as both persistence-layer and API-layer types rather than
duplicating identical field definitions. Revisit this if request/response
shapes ever need to diverge from the domain model (e.g. a create-incident
request that shouldn't accept a client-supplied `id`).

**Server Components by default.** Every page fetches data directly on the
server; the only Client-side interactivity needed anywhere is none at all —
status filtering on the Case list and incident switching on the Dashboard are
done via `<Link>` and URL search params, and the "Run analysis" button is a
plain `<form action={serverAction}>`. This means the backend URL is never
exposed to the browser and no CORS configuration was needed on the FastAPI
side.

**Floating-point display bug found via browser testing.** Testing against
the 600-row synthetic dataset (rather than the "nice" numbers in hand-written
tests) surfaced real `IEEE754` artifacts like `3.7199999999999998` in both
the frontend's locally-computed correction domains and the backend's
`reason` prose (e.g. `4.22 - 0.5` in Python). Fixed with display-only
rounding on both sides — `roundForDisplay()` in
`frontend/lib/correction.ts` and `format_value()` in
`backend/app/engine/_formatting.py` — while `certificate`/`witness`
structured fields keep full precision for audit purposes.
