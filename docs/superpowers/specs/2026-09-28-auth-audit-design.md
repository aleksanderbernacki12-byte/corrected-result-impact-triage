# Authentication and Audit Log — Design

Date: 2026-09-28
Status: approved
Builds on: Gate 33 (`gate-33-import-hardening`) and the case import page. Today every API route is open, the database schema is created by `Base.metadata.create_all()`, and there is no user model.

## Goal

A partner laboratory can run the app with a handful of named users. Every request is tied to an authenticated person with a role, and every security event, change and read of data is recorded in an append-only, tamper-evident audit log.

## Scope

In scope:
- Alembic migrations, replacing `create_all()`.
- Email + password login with mandatory TOTP two-factor authentication.
- Two roles: `reviewer` and `admin`.
- User administration via a backend CLI.
- An audit log that covers security events, changes and reads, hash-chained, with a verify command and an admin-only view.

Out of scope:
- A user administration UI.
- Self-registration and password reset by email.
- SSO/OIDC (PROJECT_CONTEXT.md §22).
- Several labs or tenants in one installation.
- External anchoring of the hash chain, beyond printing the latest hash so it can be kept outside the system.

## Approach

**FastAPI owns authentication, sessions, authorization and auditing. Next.js is a thin layer** that keeps the session token in a cookie and forwards it.

The browser never calls the backend directly: server components, server actions (`app/actions.ts`) and the export route handler all call it server-side via `lib/api.ts`. So the backend can require a bearer token on every route, and port 8000 can be closed to the outside.

Rejected alternatives:
- **Next.js owns login (Auth.js/Better Auth) and the backend trusts an internal key.** Users and audit end up in a different system than the data. The backend has to trust whatever user id Next.js sends, and a leaked internal key gives full access. Audit rows cannot share a transaction with the change they record.
- **External identity provider (Keycloak/Zitadel).** Gives 2FA, roles and lockout for free but is a heavy extra service to operate. It is the wrong size for a pilot with a handful of users.

Sessions are rows in the database, not JWTs, so they can be revoked immediately on logout, on disabling a user, or on a password change.

## 1. Data model and migrations

### Alembic

- `0001_baseline` recreates today's four tables (`incidents`, `historical_cases`, `historical_rules`, `analysis_results`) exactly as they are.
- A database created by `create_all()` (for example the existing Docker demo volume) is marked with `alembic stamp 0001_baseline` and then upgraded. It does not need to be rebuilt.
- `create_all()` in the FastAPI `lifespan` is removed. The container runs `alembic upgrade head` on start.
- Migrations use batch mode (`render_as_batch=True`), because SQLite does not support `ALTER` fully.
- A test runs `alembic check` against the ORM models and fails if they differ. No one can change a model without writing a migration.

### New tables (`0002_audit_log`, `0003_users_sessions`)

The audit table comes first, so each migration lands together with the code that uses it.

`users`
- `id` (primary key)
- `email`: unique, stored in lower case
- `password_hash`: Argon2id
- `role`: `reviewer` or `admin`
- `totp_secret`: encrypted with Fernet under `TOTP_ENCRYPTION_KEY`, nullable until enrollment
- `totp_enabled`: boolean
- `totp_last_used_step`: integer, nullable; used to refuse reuse of a code
- `must_change_password`: boolean
- `failed_password_count`: integer
- `failed_totp_count`: integer
- `locked_until`: nullable timestamp
- `created_at`
- `disabled_at`: nullable timestamp

`sessions`
- `id` (primary key)
- `token_hash`: SHA-256 of the token; the token itself is never stored
- `user_id`
- `created_at`, `last_seen_at`, `expires_at`
- `revoked_at`: nullable timestamp
- `mfa_verified`: boolean

`audit_log`
- `seq`: gapless sequence number
- `occurred_at`: UTC
- `actor_user_id`: nullable, empty for a failed login with an unknown email
- `actor_email`: the email as entered or as stored, or `cli`
- `action`: for example `auth.login_failed`, `case.view`, `import.cases`
- `target_type`, `target_id`: nullable
- `outcome`: `success`, `denied` or `error`
- `ip`: nullable
- `details`: JSON
- `prev_hash`, `hash`

Users are never deleted, only disabled, so audit rows never point at a user who does not exist.

## 2. Login, 2FA and authorization

### Flow

1. `POST /api/auth/login` with email and password. On success it returns a new session with `mfa_verified=false`. Such a session can only be used for the 2FA endpoints and for changing the password.
2. If `totp_enabled=false`: `POST /api/auth/mfa/enroll` returns a provisioning URI and the secret, which the frontend shows as a QR code and as a key to type in. Calling it again before the first code is confirmed returns the same secret, so reloading the page keeps the QR code the user already scanned.
3. `POST /api/auth/mfa` with the 6-digit code marks the session `mfa_verified=true`. The first valid code after enrollment also sets `totp_enabled=true`. A wrong code returns `422`, a locked account `429`.
4. If `must_change_password` is set, every route except `POST /api/auth/password`, `POST /api/auth/logout` and `GET /api/auth/me` returns `403` with the reason `password_change_required` until the password is changed. The new password must be at least 12 characters.
5. `POST /api/auth/logout` revokes the session.
6. `GET /api/auth/me` returns email, role, `mfa_verified` and `must_change_password`, so the frontend can route to the right step.

### Protection

- 5 failed attempts lock the account for 15 minutes. Password failures and TOTP failures are counted separately, and each counter resets on success in its own step.
- The error message is the same whether the email exists or not, and a password hash is still computed for an unknown email so the timing does not differ.
- A TOTP code is valid for its time step plus or minus one. A step at or before `totp_last_used_step` is refused, so a code cannot be reused.
- Every login creates a new session token (no session fixation).
- A session expires after 30 minutes without activity or 12 hours after it was created, whichever comes first.
- A password change revokes all other sessions of that user. Disabling a user revokes all their sessions.

### Authorization in the backend

A FastAPI dependency `require_user(role)` protects every route except `/health` and `/api/auth/*`. It requires a valid session with `mfa_verified=true` and a user that is not disabled. A missing or invalid session returns `401`, and a role that is too low returns `403`.

| Role | May |
|---|---|
| `reviewer` | Read incidents, cases, results and evidence. Run analysis. Export. |
| `admin` | Everything a reviewer may do, plus create incidents and rules, import cases, and read the audit log. |

### User administration (CLI)

`python -m app.cli` with the subcommands:
- `create-user --email … --role reviewer|admin`: prints a one-time password, sets `must_change_password=true`.
- `disable-user --email …`
- `reset-mfa --email …`: clears the TOTP secret, for a lost phone.
- `reset-password --email …`: prints a new one-time password.
- `issue-token --email …`: prints a session token that skips the 2FA step, for scripts such as `scripts/seed_demo_incident.py`. It needs the same shell access as `create-user`, and the user must already have changed their one-time password.
- `verify-audit` (section 3).

All user commands are written to the audit log with the actor `cli`.

### Next.js

- A login page (`/login`) with the steps password → TOTP (or enrollment with QR code) → password change when required.
- The session token is kept in an httpOnly cookie with `Secure` and `SameSite=Lax`. `lib/api.ts` and the export route handler read it and send it as `Authorization: Bearer`.
- `proxy.ts` (the Next.js 16 convention) sends a request without a session cookie to `/login`. This is for the user experience only; the backend always decides.
- A `401` from the backend clears the cookie and sends the user to `/login`.
- The UI hides admin-only actions (the import link, the audit page) from a reviewer. The backend still refuses them.
- Server actions already check the origin, which protects against CSRF.
- In `docker-compose.yml`, port 8000 is bound to `127.0.0.1` only, so the backend is not reachable from other machines. The host itself can still reach it, which the seed script needs.

## 3. Audit log

### What is logged

- **Security events:** login success and failure, 2FA success and failure, lockout, logout, password change, 2FA enrollment, and CLI actions on users.
- **Changes:** incident or rule created, case import (row count, SHA-256 of the file, chosen timezone), analysis run, export (the filters used).
- **Reads:** incident, case list (page and filter), single case, results and evidence package. The same page read twice gives two rows.
- **Denied access:** wrong role or invalid session, with the outcome `denied`.
- **Rejected imports:** a `422` or `409` from the case import, with the outcome `error`.
- Not logged: a `404` for an id that does not exist, and `GET /api/auth/me`, which the frontend calls on every page.
- **Reads of the audit log itself.**

### Transactions and failure behaviour

- A `success` row is written in **the same transaction** as the change it records. If the change rolls back, so does the audit row, and the other way around.
- `denied` and `error` rows are written in their own transaction, because the main transaction has been rolled back.
- Fail-closed: if the audit row cannot be written, the request fails with `500`. No action completes without being logged.

### Hash chain

- `hash = SHA-256(prev_hash + canonical JSON of the row's fields except hash)`. Canonical JSON means sorted keys, no extra whitespace, and UTC time in ISO 8601 format.
- The first row has `prev_hash` set to 64 zeros.
- The next `seq` and the previous `hash` are read inside the same write transaction. SQLite allows only one writer at a time, so the chain cannot fork.
- Known limitation: moving to Postgres would need an explicit lock (for example `SELECT … FOR UPDATE` on a chain-head row). It is recorded in the gate report.
- `python -m app.cli verify-audit` walks the whole chain and reports the first row that does not match, any gap in `seq`, and the latest `seq` and `hash`.
- The latest hash can be kept outside the system, for example in an email to the lab. That is the only way to detect rows removed from the end of the chain.
- The chain detects changed rows. It cannot prevent them.

### IP address

Next.js forwards the `X-Forwarded-For` header it received, and the backend records its last entry. Next.js only fills that header in when the client did not send one, so without a reverse proxy in front that overwrites or appends to it, the recorded IP is whatever the client claims. Known limitation, recorded in the gate report: the IP is only trustworthy behind a reverse proxy.

### Reading the log

- `GET /api/audit` is admin-only. It is paginated and can be filtered by user, action, target and time range.
- `GET /api/audit/export` returns the filtered log as CSV. A cell that starts with `=`, `+`, `-`, `@`, a tab or a carriage return gets a leading `'`, because login emails and case ids reach the file unfiltered and a spreadsheet would run them as formulas.
- An admin page `/audit` in the frontend shows the log and links to the CSV export.

## 4. Testing

### Existing tests (222)

- The API tests get a fixture that creates an admin with 2FA done and sends its session. The tests change only in their setup, not in what they check.
- The engine and service tests are unaffected.

### New tests

Migrations:
- `upgrade head` works on an empty database.
- A demo database created by `create_all()` can be stamped and upgraded with no data loss.
- `alembic check` finds no difference between migrations and models.

Authentication:
- Every protected route without a session returns `401`.
- A session with `mfa_verified=false` returns `401` on protected routes.
- A reviewer who tries to write gets `403`.
- The account locks after 5 attempts and unlocks after 15 minutes.
- A TOTP code cannot be reused.
- An expired or revoked session is refused, and so is a disabled user.
- A password change revokes the user's other sessions.
- The error message is the same whether the email exists or not.

Coverage:
- A test walks every route in `app.routes` and requires that each one either depends on `require_user` or is on an explicit list of open routes. A new route cannot become unprotected by accident.

Audit:
- Every protected route produces exactly one audit row with the right action and actor.
- A change that rolls back leaves no audit row.
- If the audit row cannot be written, the request fails.
- `verify-audit` detects a changed row, a row deleted in the middle, and a changed hash.

Every new protection is verified by the project's own rule: revert the fix and watch the test fail.

### Frontend

A Playwright run of the whole flow: login → 2FA enrollment → password change → dashboard. A reviewer does not see the import link. The audit page shows the events that just happened.

## Configuration

- `TOTP_ENCRYPTION_KEY` (required): a Fernet key. The backend refuses to start without it.
- `SESSION_COOKIE_SECURE` (frontend): `true` by default, `false` only for local development over plain HTTP.
- README and `docker-compose.yml` are updated.

SQLite transactions start with `BEGIN IMMEDIATE`, which takes the write lock up front. Every request writes an audit row anyway, and it means two requests can never read the same chain head.

New backend dependencies: `alembic`, `argon2-cffi`, `pyotp`, `cryptography`. New frontend dependency: a QR code renderer.

## Delivery order

One commit and a green test suite after each step:

1. Alembic baseline and the `stamp` path for an existing database.
2. Users and sessions tables, the user CLI, login and 2FA in the backend.
3. `require_user` on all routes, plus the coverage test.
4. Audit log with hash chain, `verify-audit` and `/api/audit`.
5. Frontend: login, 2FA, password change, cookie handling, role-aware UI and the audit page.
6. Docker and README, a dry run from a clean clone, and `docs/GATE_34_REPORT.md`.
