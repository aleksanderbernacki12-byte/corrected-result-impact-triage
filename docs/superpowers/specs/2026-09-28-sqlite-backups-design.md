# SQLite Backups for the Pilot — Design

Date: 2026-09-28
Status: approved
Builds on: the TLS proxy (Caddy) on top of Gate 34. Everything the pilot keeps lives in one SQLite file in the `backend_data` volume: incidents, cases, results, users, sessions and the hash-chained audit log. Losing the server today loses all of it.

## Goal

Every hour, a consistent, audit-verified copy of the database is encrypted on the server and stored outside it, inside the EU. A lost server or a bad change can be undone from the last good copy, and a backup that stops working is noticed.

## Scope

In scope:
- a `backup` Compose service that runs hourly;
- a `snapshot` CLI command;
- encrypted off-site copies with restic, plus a short local history;
- a restore script;
- a health check and an optional heartbeat ping;
- documentation;
- a dry run that includes a full restore.

Out of scope:
- ordering the storage and creating the SSH key (the README gives the steps);
- backups of the host's other files;
- continuous replication (Litestream was rejected, see Approach).

## Where copies go

Off-site copies go to storage inside the EU, by default a Hetzner Storage Box over SFTP. They are encrypted on the server before upload, so the storage provider cannot read them. The last 24 copies are also kept on the server for quick recovery from mistakes. They are unencrypted, but sit on the same server as the live database, so they expose nothing new.

## Approach

**restic in a backup container built from the backend image.** restic encrypts on the client, stores only changed data, applies retention rules and verifies its repository with `restic check`. Building on the backend image gives the container the app's CLI, so each snapshot's audit chain can be verified before it is uploaded.

Rejected alternatives:
- **Litestream:** continuous replication that loses only seconds of data. It requires switching SQLite to WAL mode and letting Litestream run checkpoints, which changes how the database and the `BEGIN IMMEDIATE` write lock behave. For a pilot whose data changes mostly at import and analysis, that is more risk than benefit.
- **A hand-written script with `sqlite3 .backup`, `age`/`gpg`, `rclone` and cron:** retention, encryption and verification would all be hand-built, which is where home-made backups usually fail.

## Components

### `python -m app.cli snapshot --to <path>`

- Copies the live database to `<path>` with SQLite's backup API in a single step, which holds a read lock for the whole copy, so no write can commit halfway and the copy is one point in time. It uses its own plain connection: a backup from a connection that holds a write transaction (every engine connection starts with `BEGIN IMMEDIATE`) never runs.
- Refuses to overwrite an existing file and exits `1`.
- Then runs the audit chain check against the copy. Output and exit codes match `verify-audit`: `0` intact, `2` broken. Checking the copy, not the live file, is what proves that the file about to be uploaded is sound.

### `backup` service

- **Image:** `backup/Dockerfile`, `FROM` the backend image. It adds `openssh-client` and the `restic` binary copied from the official `restic/restic` image.
- **Volumes:** `backend_data` (read-write, because SQLite's backup API needs to take its lock) and a new `local_backups`. SSH files are mounted read-only from `./backup/ssh/`. There is no published port.
- **Loop:** `backup/run.sh` runs one cycle at start-up and then every hour. No host cron.

One cycle:
1. `snapshot --to /backups/triage-<UTC timestamp>.db`. If the chain is broken, nothing is uploaded. The cycle logs `BACKUP REFUSED: audit chain broken at seq N` and the heartbeat is not updated. The next hour tries again.
2. `restic backup` of that file. The first cycle initialises the repository if it does not exist yet.
3. `restic forget --prune --keep-hourly 24 --keep-daily 7 --keep-weekly 4 --keep-monthly 6`.
4. Delete all but the newest 24 files in `/backups`.
5. Once a day, `restic check`.
6. On success, write the time to `/backups/.last-success`, and ping `BACKUP_PING_URL` if it is set.

A failing step ends the cycle with an error in the log, and the heartbeat is not updated.

- **Health check:** the container is `unhealthy` when `/backups/.last-success` is missing or older than `BACKUP_MAX_AGE_SECONDS` (two hours by default).

### Configuration

- `.env`:
  - `RESTIC_REPOSITORY`, for example `sftp://uNNNN@uNNNN.your-storagebox.de:23/triage` (required);
  - `RESTIC_PASSWORD` (required);
  - `BACKUP_PING_URL` (optional).
  - `BACKUP_MAX_AGE_SECONDS` (optional, default `7200`): how old the last success may be before the container is `unhealthy`.
- `./backup/ssh/`: `id_ed25519` (the key the Storage Box accepts) and `known_hosts` (the Storage Box's host key, so the connection is verified and never trusted blindly). The directory is git-ignored except for a `.gitkeep`.
- `RESTIC_PASSWORD` and `TOTP_ENCRYPTION_KEY` must also be kept off the server, for example in a password manager. Without the first, the backups cannot be read. Without the second, nobody can sign in with their existing two-factor setup after a restore on a new server, and every user needs `reset-mfa`.

### Restore: `backup/restore.sh <snapshot-id|latest|/backups/file.db>`

Run inside the backup container, with the backend stopped:
1. Refuse if the backend answers on `http://backend:8000/health`.
2. Get the copy: `restic restore` into a temporary directory, or take the given local file.
3. Run the chain check on the copy. If it is broken, stop.
4. Rename the current database to `corrected_result_impact_triage.db.before-restore-<UTC timestamp>`, then copy the restored file into place.
5. Tell the operator to start the backend again.

## Verification

- **pytest for `snapshot`:**
  - the copy has every row and an intact chain;
  - an existing target is refused;
  - a broken chain gives exit `2`;
  - a copy taken while other threads write is consistent (chain intact, row counts match a point in time).
- **Dry run from a clean clone**, with a local SFTP server container standing in for the Storage Box:
  - a cycle uploads an encrypted copy, `restic check` passes, and the repository files are unreadable without the password;
  - **restore:** seed the demo, back up, delete `backend_data`, restore. Then all 1,000 cases are back, `verify-audit` passes, and signing in with the existing two-factor setup works;
  - **tampering:** change an audit entry in the live database. The next cycle refuses to upload and logs the reason, and the container becomes `unhealthy` once the heartbeat is older than the threshold. The threshold is lowered for the test with `BACKUP_MAX_AGE_SECONDS`.

## Documentation

- README: a "Backups" section, covering:
  - ordering a Storage Box and adding the SSH key;
  - `known_hosts`;
  - the `.env` values and where to keep the two secrets;
  - how to check backup health;
  - the restore procedure.
- `docs/GATE_34_REPORT.md`: an addendum line saying the pilot's data is now backed up off-site, hourly, with a tested restore.
