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
the browser and see any row errors as a table. Gate 34 adds sign-in with
mandatory two-factor authentication, two roles (reviewer, admin) and a
hash-chained audit log (see [`docs/GATE_34_REPORT.md`](./docs/GATE_34_REPORT.md)).

## Running the full stack

### Docker Compose

Create a `.env` file next to `docker-compose.yml`. `TOTP_ENCRYPTION_KEY`
encrypts the two-factor secrets; keep it safe: without it, nobody can sign in
with their existing two-factor setup. `SITE_ADDRESS` and `TLS_MODE` configure
the HTTPS proxy (Caddy), here for your own machine; for a server, see
[Deploying the pilot on a VPS](#deploying-the-pilot-on-a-vps).

```bash
cat > .env <<EOF
TOTP_ENCRYPTION_KEY=$(python3 -c 'import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())')
SITE_ADDRESS=localhost
TLS_MODE=internal
RESTIC_REPOSITORY=/backups/restic-local
RESTIC_PASSWORD=$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')
EOF
```

On your own machine, the hourly backups go to a restic repository inside the local
backup volume; on a server they go off-site (see [Backups](#backups)).

```bash
docker compose up --build -d   # https://localhost (the only public port); the backend listens on 127.0.0.1:8000 only
docker compose exec backend python -m app.cli create-user --email you@lab.example --role admin
```

The backend runs its database migrations each time it starts. A database
from before migrations existed is detected and upgraded in place.

Open https://localhost and sign in once with the printed one-time
password: you set up two-factor authentication and choose your own password.
Then seed the demo incident with a token for that admin:

```bash
export TRIAGE_API_TOKEN=$(docker compose exec -T backend python -m app.cli issue-token --email you@lab.example)
python3 scripts/seed_demo_incident.py http://127.0.0.1:8000 potassium_calibration_demo
```

`TLS_MODE=internal` uses a certificate from Caddy's own local authority, so the browser warns once. To trust it on macOS instead:

    docker compose cp proxy:/data/caddy/pki/authorities/local/root.crt caddy-local-root.crt
    sudo security add-trusted-cert -d -r trustRoot -k /Library/Keychains/System.keychain caddy-local-root.crt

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

### Deploying the pilot on a VPS

The pilot itself is meant to run on the lab's own server, so its data never leaves the lab: [`docs/PILOT_DEPLOYMENT_CHECKLIST.md`](./docs/PILOT_DEPLOYMENT_CHECKLIST.md) covers that installation, the demo on your own computer, and an optional demo server of your own. For a server reachable from the internet, in short:

1. Point a DNS A (and AAAA) record for your domain, e.g. `pilot.example.se`, at the server.
2. Open ports 80 and 443 (443 over UDP too, for HTTP/3). Port 80 must stay open: Let's Encrypt checks it, and Caddy uses it to redirect to HTTPS.
3. Write `.env`:

       TOTP_ENCRYPTION_KEY=<generate as above; keep a copy off the server>
       SITE_ADDRESS=pilot.example.se
       ACME_EMAIL=you@example.se
       RESTIC_REPOSITORY=<see Backups>
       RESTIC_PASSWORD=<see Backups; keep a copy off the server>

   Set up the backup storage first ([Backups](#backups), steps 1–4): Compose refuses to start without the `RESTIC_*` values.

4. `docker compose up -d --build`. Caddy obtains the certificate on the first request and renews it on its own. Then create the first admin as above.

Every service restarts on its own after a crash or a reboot (`docker compose stop` still keeps one stopped), and each service's logs are capped at 50 MB.

`ACME_EMAIL` is required in this mode: Let's Encrypt writes to it before a certificate would expire.

**Inside a lab's network** (not reachable from the internet), use the lab's certificate instead: put the certificate chain in `proxy/certs/cert.pem` and its key in `proxy/certs/key.pem`, and set `TLS_MODE=files` and `SITE_ADDRESS` to the host name the certificate is issued for.

Only Caddy is reachable from outside. It ignores `X-Forwarded-For` sent by clients and sets it to the connecting address, so the IP in the audit log is the client's real one. That holds as long as nothing else sits in front of Caddy. A CDN or load balancer in front would need `trusted_proxies` configured.

Every page carries a strict Content Security Policy, set by the frontend's proxy with a fresh nonce per request: only the app's own scripts run, and pages can't send data or forms to another origin. A browser extension that injects scripts may be blocked by it; that is expected.

### Backups

The `backup` service runs every hour. It copies the database in one step under a read lock, so the copy is one point in time, checks the copy's audit chain, and only then uploads it with restic: encrypted on the server, to storage in the EU. A copy whose audit chain is broken is never uploaded. Retention: 24 hourly, 7 daily, 4 weekly, 6 monthly. The newest 24 copies also stay on the server in the `local_backups` volume, and `restic check` verifies the repository once a day.

**Set up (once):**

1. Order a Hetzner Storage Box (or any SFTP storage in the EU) and enable SSH access.
2. `ssh-keygen -t ed25519 -N '' -f backup/ssh/id_ed25519`, then add `backup/ssh/id_ed25519.pub` to the Storage Box's authorized keys.
3. `ssh-keyscan -p 23 uNNNN.your-storagebox.de > backup/ssh/known_hosts`. Compare the fingerprint with the one in Hetzner's console.
4. In `.env`:

       RESTIC_REPOSITORY=sftp://uNNNN@uNNNN.your-storagebox.de:23/triage
       RESTIC_PASSWORD=<a long random password>
       BACKUP_PING_URL=<optional: a healthchecks.io ping URL, which emails you when backups stop>

5. `docker compose up -d --build`. The first cycle creates the repository.

**Keep two secrets off the server**, for example in a password manager: `RESTIC_PASSWORD` (without it, the backups cannot be read) and `TOTP_ENCRYPTION_KEY` (without it, nobody can sign in with their existing two-factor setup after a restore, and every user needs `reset-mfa`).

**Check:** `docker compose ps` shows `backup` as `healthy` when the last successful cycle is under two hours old. `docker compose logs backup` shows each cycle.

**Restore:**

    docker compose stop backend backup
    docker compose run --rm backup /backup/restore.sh latest     # or a snapshot id, or /backups/triage-<time>.db
    docker compose up -d

The restore checks the copy's audit chain before anything changes, and keeps the replaced database as `….before-restore-<time>`. List the snapshots with `docker compose run --rm backup sh -c '. /backup/restic-env.sh && run_restic snapshots'`.

### Without Docker (local development)

```bash
# backend
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export TOTP_ENCRYPTION_KEY=$(python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')
python -m app.db.migrate
python -m app.cli create-user --email you@lab.example --role admin
uvicorn app.main:app --reload                # http://127.0.0.1:8000

# frontend (separate shell)
cd frontend
npm install
SESSION_COOKIE_SECURE=false API_BASE_URL=http://127.0.0.1:8000 npm run dev   # http://127.0.0.1:3000
```

Keep the same `TOTP_ENCRYPTION_KEY` between runs. Sign in once, then seed
with `TRIAGE_API_TOKEN=$(python -m app.cli issue-token --email you@lab.example)`
and `python3 scripts/seed_demo_incident.py` as above.

## Users and audit

Everyone signs in with email, password and a code from an authenticator app.
Reviewers can read, analyze and export. Admins can also create incidents and
rules, import cases and read the audit log (`/audit`).

Operator commands (with Docker, prefix them with `docker compose exec backend`):

| Command | Does |
|---|---|
| `python -m app.cli create-user --email … --role reviewer\|admin` | Creates a user and prints a one-time password |
| `python -m app.cli reset-password --email …` | Prints a new one-time password and ends the user's sessions |
| `python -m app.cli reset-mfa --email …` | Clears two-factor setup (lost phone); set up again at next sign-in |
| `python -m app.cli disable-user --email …` | Disables the user and ends their sessions |
| `python -m app.cli issue-token --email …` | Prints a session token for scripts |
| `python -m app.cli verify-audit` | Checks the audit hash chain and prints the latest hash |

Give a one-time password to its owner in person or over another channel than
the email address: whoever uses it first sets up the two-factor
authentication. Five wrong passwords or codes lock the account for 15
minutes. Sessions end after 30 idle minutes and after 12 hours.

Every sign-in, change, read and denied request is written to the audit log,
each entry chained to the previous one by SHA-256. `verify-audit` finds a
changed or deleted entry. To also notice entries removed from the end, save
the latest hash it prints somewhere off the server, for example in an email
to the lab.

By default the API stores data in `backend/corrected_result_impact_triage.db`
(SQLite). Set `DATABASE_URL` to point at Postgres or elsewhere.

## API surface (Phase 3, extended in Phase 5)

Every route except `/health` and `/api/auth/*` needs
`Authorization: Bearer <session token>`; the Next.js server adds it from the
session cookie.

```text
POST   /api/auth/login                  # email + password -> session token (second factor still needed)
POST   /api/auth/mfa/enroll             # QR provisioning URI + secret, until TOTP is set up
POST   /api/auth/mfa                    # 6-digit code -> session verified
POST   /api/auth/password               # change password (required after a one-time password)
POST   /api/auth/logout
GET    /api/auth/me

GET    /api/audit                       # admin only; paginated, filters: actor_email, action, target_type, target_id, since, until
GET    /api/audit/export                # admin only; CSV of the filtered log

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
- **Values:** plain decimal numbers only - no `NaN`/`inf`. A censored value
  such as `<2.0` or `>100` is imported with its sign, but it can't be
  replayed as an exact value, so its case is always `NON_REPLAYABLE` and
  left for manual review.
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
  PILOT_DEPLOYMENT_CHECKLIST.md  # demo on your own computer, installation at the lab, optional demo server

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
