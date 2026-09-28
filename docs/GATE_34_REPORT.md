# Gate 34: Sign-in, Roles and Audit Log

Date: 2026-09-28
Scope: `corrected-result-impact-triage/` from commit `747a829` (after the case import page), on branch `auth-audit`
Objective: before any partner data goes in, tie every API request to a signed-in person with a role, and record every security event, change and read in a log whose later alteration can be detected. Spec: [`docs/superpowers/specs/2026-09-28-auth-audit-design.md`](./superpowers/specs/2026-09-28-auth-audit-design.md). Plan: [`docs/superpowers/plans/2026-09-28-auth-audit.md`](./superpowers/plans/2026-09-28-auth-audit.md).

## Result: every data route requires a signed-in role and writes one audit entry; sign-in needs a password and a TOTP code; the audit chain detects edits. 327/327 backend tests (222 before).

Why this gate: Gate 33 declared the app `READY_FOR_PARTNER_DATA`, but every route was open to anyone who could reach port 8000, and there was no record of who looked at what.

---

## 1. What was built

**Migrations.** Alembic replaces `create_all()`. `0001_baseline` is the schema as of `747a829`; `0002_audit_log` and `0003_users_sessions` add the new tables. The container runs `python -m app.db.migrate` on start. It stamps a database from before migrations as `0001_baseline` and upgrades it in place, so the existing Docker demo volume keeps its data. A test runs `alembic check` so no model can change without a migration.

**Sign-in.** Email + password (Argon2id), then a TOTP code (mandatory for everyone). The first sign-in enrolls the authenticator app (QR code plus a typed key) and forces a change of the one-time password. Protections:
- 5 wrong passwords or codes lock the account for 15 minutes.
- An unknown email and a wrong password get the same answer and take the same time.
- A TOTP code works once.
- Sessions are database rows looked up by the SHA-256 of an opaque token, so they can be revoked. They end after 30 idle minutes and after 12 hours. A password change ends the user's other sessions.
- TOTP secrets are encrypted with Fernet under `TOTP_ENCRYPTION_KEY`, and the API refuses to start without that key.

**Roles.** A reviewer may read, analyze and export. An admin may also create incidents and rules, import cases and read the audit log. A test walks every route and fails if one is neither role-protected nor on an explicit list of open routes (`/health`, `/api/auth/*`). A second test pins the admin-only set.

**Audit log.** Covered:
- sign-in, 2FA, lockout, password change and sign-out;
- CLI user commands (actor `cli`);
- creation of incidents and rules, imports (file SHA-256, row count, timezone) and analysis runs;
- every data read (incident, case list and page, case, results, evidence, export);
- denied requests and rejected imports;
- reads of the audit log itself.

A success entry shares the transaction of the change it records. A denied or rejected request is rolled back and its entry committed on its own. If the entry cannot be written, the request fails (tested). Each entry carries the SHA-256 of the previous one. `python -m app.cli verify-audit` reports the first entry that does not match and prints the latest hash to keep off the server. SQLite transactions start with `BEGIN IMMEDIATE`, so two requests cannot read the same chain head.

**Operator CLI.** `create-user`, `disable-user`, `reset-mfa`, `reset-password`, `issue-token` (a verified session for scripts such as the seed script), `verify-audit`.

**Frontend.** The Next.js server keeps the token in an httpOnly, `SameSite=Lax`, `Secure` cookie and forwards it with `X-Forwarded-For` on every backend call. It has:
- pages for sign-in, 2FA (enrollment or code) and password change;
- `proxy.ts`, which sends visitors without a cookie to `/login`;
- a header that shows the user, role and "Sign out";
- an import link and an audit page (`/audit`, filterable, CSV export) that only admins see.

**Deployment.** In Compose, port 8000 is bound to `127.0.0.1`, and `TOTP_ENCRYPTION_KEY` comes from `.env` (git-ignored).

## 2. Tests

327 backend tests, up from 222. All 222 existing API tests pass unchanged through an admin fixture; only their setup moved from `:memory:` to a database file per test, because a shared single connection cannot hold two `BEGIN IMMEDIATE` transactions.

Each new protection was checked by removing it and watching its test fail:

| Removed | Failing test | Result |
|---|---|---|
| `BEGIN IMMEDIATE` | `test_concurrent_appends_never_fork_the_chain` (4 threads × 50 appends) | Failed 3 of 3 runs with `IntegrityError` (duplicate `seq`) |
| TOTP reuse guard | `test_a_code_cannot_be_used_twice` | Failed |
| Role on `GET /api/rules/{rule_id}` | `test_every_route_requires_a_role_or_is_explicitly_open` | Failed, naming the route |
| Audit call in `create_incident` | `test_creating_an_incident_and_a_rule_is_audited` | Failed |
| Spreadsheet formula defusing | `test_the_export_defuses_spreadsheet_formulas` | Failed |

Frontend: `tsc --noEmit`, `eslint` and `next build` are clean.

## 3. Dry run from a clean clone

The branch was cloned into an empty directory and the README's Docker section followed as written.

| Step | Found | Fixed in |
|---|---|---|
| Create `.env` | The key command needed `cryptography` on the host. Without it, `echo` wrote an **empty key** and printed no error. | `b4cac13` "Generate the key with the standard library" (32 random bytes, urlsafe base64, which is what a Fernet key is) |
| `docker compose up --build -d` | Migrations ran, API started | – |
| `curl 127.0.0.1:8000/api/incidents` | `401` | – |
| Port 8000 from the LAN address | Closed; 3000 open | – |
| `create-user`, sign-in, `issue-token`, seed script | Seeded 1,000 cases and analyzed them | – |

## 4. Browser flow (Playwright, against the dry-run stack)

1. Opening `/` without a session redirected to `/login`.
2. Signing in with the one-time password showed the enrollment page with a QR code and a key. Screenshot: `gate34-02-mfa-enroll.png`.
3. A code computed from the key led to `/login/password`. A wrong current password showed "The current password is wrong."; a valid change led to `/`.
4. **Defect found and fixed:** after sign-in, and after sign-out, the header kept its previous state until a full reload. The root layout was not re-rendered on the action's redirect. Fixed by revalidating the root layout in the sign-in, password and sign-out actions (`ed694dc`), then re-verified: the header updates at once in both directions.
5. The admin saw "Import cases" and "Audit log". Screenshot: `gate34-04-admin-incident.png`.
6. A reviewer created with the CLI went through enrollment and the password change. The reviewer saw neither link, and `/audit` and `/incidents/{id}/import` returned 404. Screenshot: `gate34-06-reviewer-incident.png`.
7. Five wrong passwords for the reviewer locked the account; the right password was then refused.
8. The admin's `/audit` listed all 47 events in order with outcome and IP. Filtering by the reviewer and `auth.locked` gave the one lockout entry, and the CSV export returned it with its hashes. Screenshot: `gate34-07-audit-log.png`.
9. `verify-audit` reported 50 intact entries. After `actor_email` was changed directly in SQLite on entry 3, it reported `BROKEN at seq 3` and exited with status 2.

Screenshots are in `~/.playwright-mcp/` on the machine that ran the gate, not in the repo.

## 5. Deviations from the plan

- **Route inventory.** FastAPI 0.141 keeps each included router as one `_IncludedRouter` entry in `app.routes`. The route inventory therefore uses `fastapi.routing.iter_route_contexts`, which yields the prefixed path and dependencies.
- **Scale scripts.** `gate31_scale_test.py` imports `gate30_scale_test.py`, which overwrites `DATABASE_URL` at import time. The scripts now migrate their own `DB_PATH` instead of reading the environment.
- **Alembic config.** `alembic.ini` sets `path_separator = os` to silence a deprecation warning.
- **Header fix.** The fix from §4 step 4.

## 6. Known limitations (not fixed)

- ~~**The recorded IP is only trustworthy behind a reverse proxy.**~~ Resolved afterwards for the Compose stack: Caddy is now the only public entry and overwrites `X-Forwarded-For`. In the dry run, a request with `X-Forwarded-For: 6.6.6.6` through Caddy was recorded with the real address, while the same request sent straight to the frontend inside the network was recorded as spoofed. Local development without Docker (`next dev`) still takes the header on trust.
- **The chain detects changes but cannot prevent them.** Entries removed from the end are only noticed if the latest hash printed by `verify-audit` was saved elsewhere. Someone with write access to the database can also rewrite the chain from any point onward; the saved hash is the only defence against that too.
- **SQLite only.** On Postgres, the chain would need an explicit lock, because `BEGIN IMMEDIATE` is SQLite syntax.
- **Lockout as denial of service.** Anyone who knows a user's email can keep that account locked with five wrong passwords every 15 minutes.
- **One-time passwords.** Whoever uses a one-time password first enrolls the second factor, so it must reach its owner over a separate channel (README).
- **Page-level refusals are not audited.** A reviewer who opens `/audit` or an import page gets a 404 from the frontend before any backend call, so there is no `access.denied` entry. No data is read. A direct backend call is refused and audited.
- ~~**Results CSV export.** The existing results export (`/results/export`) does not defuse spreadsheet formulas, unlike the new audit export. This gap predates this gate and is a follow-up.~~ Fixed afterwards: both exports use `app/csv_safety.spreadsheet_safe`, which prefixes text only, so a negative value such as `-2.1` stays a number.
- **Old databases.** Databases from before per-incident case ids (`0bf2451`) are still not migrated. The README's instruction to delete and re-seed them stands; `migrate` would stamp them as the current baseline.
- **Backups (added afterwards).** The database is copied hourly under a read lock that covers the whole copy, the copy's audit chain is checked, and it is uploaded encrypted with restic to EU storage. A restore was tested end to end in a dry run: all 1,000 cases back, chain intact, and sign-in with the existing two-factor setup working. A tampered log is refused and not uploaded. The backup holds the same data as the server, so whoever holds `RESTIC_PASSWORD` can read everything.
- **Censored values (added afterwards).** A value reported as a limit, such as `<2.0` or `>100`, is imported with its sign instead of stopping the file, and its case is always `NON_REPLAYABLE` with a reason asking for manual review. The engine never sees the limit as an exact value. Checked in a dry run: the case table, case detail and evidence package show `<3.0` with no correction range. The results CSV keeps `original_value` numeric (`3.0`) and puts the sign in its own `censoring` column, so a script can still read the values as numbers.
- **Content Security Policy (added afterwards).** Every page sends a nonce-based CSP (`script-src 'self' 'nonce-…' 'strict-dynamic'`, `form-action 'self'`, `connect-src 'self'`, `frame-ancestors 'none'`). An injected inline script or event handler does not run. Checked in a browser dry run through the whole flow, from sign-in to sign-out, with no violations.

## 7. Verdict

### `READY_FOR_PARTNER_PILOT`

Every request that touches data is tied to a signed-in person with a role and leaves one audit entry, and the entries detect later edits. The Compose stack now puts a Caddy proxy with TLS in front of the frontend (see the README's deployment section). Deploy it with a real domain or the lab's certificate before real partner data goes in.
