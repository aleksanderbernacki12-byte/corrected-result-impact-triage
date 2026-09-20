# Corrected Result Impact Triage

Retrospective materiality triage for corrected laboratory results. See
[`PROJECT_CONTEXT.md`](./PROJECT_CONTEXT.md) for the full specification.

## Status: all six phases complete, section 24 Definition of Done met

Implemented: the deterministic materiality engine (Phase 1), the
incident-level entities and bulk-analysis service (Phase 2), the
SQLite-backed persistence layer and FastAPI MVP routes (Phase 3), the
generated 600-row synthetic potassium incident (Phase 4), the Next.js
frontend covering all four required screens (Phase 5), CSV result export
(Phase 6), and Docker Compose (section 24). Every item in section 24's
checklist — clone, `docker compose up`, open the frontend, import the demo
incident, analyze 500+ cases, view/filter classifications, open a case, see
the full explanation, export results — is done and verified against a
running containerized stack.

## Running the full stack

### Docker Compose

```bash
docker compose up --build      # http://127.0.0.1:3000 (frontend), http://127.0.0.1:8000 (backend)
python3 scripts/seed_demo_incident.py   # imports + analyzes the Phase 4 synthetic incident
```

`scripts/seed_demo_incident.py` posts `sample_data/`'s three files to a
running backend (`incident.json` to `/api/incidents`, both entries of
`historical_rules.json` to `/api/rules`, `potassium_incident.csv` to the
import endpoint) and triggers `/api/incidents/{id}/analyze`, so section 24
steps 4-5 are one command instead of four hand-typed `curl`s. It takes an
optional base URL argument for backends running elsewhere.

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

POST   /api/incidents/{id}/cases/import     # multipart CSV upload
GET    /api/incidents/{id}/cases            # list cases for an incident
GET    /api/cases/{id}                      # a single case

POST   /api/incidents/{id}/analyze          # bulk analysis, persists AnalysisResult rows
POST   /api/cases/{id}/analyze              # single-case analysis

GET    /api/incidents/{id}/results?status=MATERIAL
GET    /api/cases/{id}/result               # latest result for one case
GET    /api/cases/{id}/results              # full audit history for one case
GET    /api/results/{id}/evidence           # full evidence package
GET    /api/incidents/{id}/results/export   # CSV download, optional ?status filter
```

The three GET routes and `/api/cases/{id}/results` were added during Phase 5
because the frontend's Case list and Case detail screens (section 14) had no
way to fetch that data otherwise.

## Layout

```text
docker-compose.yml   # backend + frontend services; SQLite replaces the "database" service (section 8)

scripts/
  seed_demo_incident.py   # posts sample_data/ to a running backend and triggers analysis

backend/
  app/
    domain/        # CorrectionDomain, DecisionRule, MaterialityResult, EvidencePackage, and
                    # the Incident/HistoricalCase/HistoricalRule/AnalysisResult entities
    engine/         # evaluate_materiality() and the per-rule-type evaluators
    services/       # analyze_incident(), incident/rule/case persistence, CSV import, evidence
    db/             # SQLAlchemy ORM models + session
    api/            # FastAPI routers (incidents, rules, cases, analysis)
    main.py         # FastAPI app wiring
  scripts/
    generate_potassium_incident.py   # builds the sample_data/ synthetic incident
  tests/            # pytest suite: engine, services, and API tests (via FastAPI TestClient)
                     # including the potassium demo cases A-D at every layer
  Dockerfile        # python:3.12-slim, installs requirements.txt, runs uvicorn

sample_data/
  incident.json            # the demo Incident
  historical_rules.json    # RULE-K-V3 (IntervalRule) and RULE-REVIEW-CONJ-1 (ConjunctionRule)
  potassium_incident.csv   # 600 HistoricalCase rows, section 18 column format

frontend/
  app/
    page.tsx                         # incident list (landing page)
    dashboard/page.tsx                # Dashboard screen: metrics + Review Compression Ratio
    incidents/[incidentId]/page.tsx   # Incident page screen
    incidents/[incidentId]/cases/     # Case list screen (status filter via URL, no client state)
    cases/[caseId]/page.tsx           # Case detail screen: evidence + audit history
    incidents/[incidentId]/results/export/route.ts   # proxies the backend's CSV export
    actions.ts                        # Server Action: POST /analyze without exposing the API to the client
  components/
    IncidentSummary.tsx, CaseTable.tsx, CaseDetail.tsx, EvidencePanel.tsx, StatusBadge.tsx
  lib/
    api.ts       # server-only fetch client (never runs in the browser, no CORS needed)
    types.ts      # TypeScript mirror of the backend's Pydantic domain models
    metrics.ts    # Review Compression Ratio / review queue formulas (section 14/25)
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
