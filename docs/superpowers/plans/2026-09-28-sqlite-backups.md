# SQLite Backups Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every hour, an audit-verified copy of the pilot database is encrypted and stored off-site in the EU, a short local history is kept, and a tested restore brings it back.

**Architecture:**
- A new CLI command `snapshot` copies the live database with SQLite's backup API in one step (a read lock for the whole copy), then verifies the audit chain in the copy. Executing showed that copying under the engine's `BEGIN IMMEDIATE` hangs: `sqlite3_backup_step` returns `SQLITE_LOCKED` when its own connection holds a write transaction, and Python retries forever. `app/db/snapshot.py` therefore uses a plain connection.
- A `backup` Compose service runs one cycle every hour: snapshot, `restic backup` over SFTP, retention, local pruning, a daily `restic check` and a heartbeat.
- `restore.sh` puts a verified copy back in place.

**Tech Stack:** Python/SQLAlchemy (existing backend), SQLite backup API, restic 0.19.1, OpenSSH, Docker Compose, POSIX sh.

**Spec:** [docs/superpowers/specs/2026-09-28-sqlite-backups-design.md](../specs/2026-09-28-sqlite-backups-design.md)

---

## Conventions

- Start with `git status` and `git log --oneline -5` in the repo root. Work on a branch `sqlite-backups`.
- Backend commands run from `backend/`: `.venv/bin/python -m pytest -q`. The suite has 329 tests and must stay green.
- Commit messages in English, saying why, ending with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Stage files by name.

## File structure

- Create `backend/app/db/snapshot.py`: `create_snapshot(engine, target)`, the locked SQLite backup.
- Modify `backend/app/cli.py`: the `snapshot` command, sharing the chain report with `verify-audit`.
- Create `backup/Dockerfile`: backend code plus `restic` and `openssh-client`.
- Create `backup/restic-env.sh`: the one place that builds the restic SSH options.
- Create `backup/run.sh`: the hourly loop and one cycle.
- Create `backup/restore.sh`: restore a copy.
- Create `backup/healthcheck.py`: the heartbeat check.
- Create `backup/ssh/.gitkeep`: the mount point for the key and `known_hosts` (contents git-ignored).
- Create `.dockerignore` at the repo root: `backup/Dockerfile` builds from the root, which must not send `frontend/node_modules` or `.venv`.
- Modify `docker-compose.yml`, `.gitignore`, `README.md`, `docs/GATE_34_REPORT.md`.

---

### Task 1: The `snapshot` command

**Files:**
- Create: `backend/app/db/snapshot.py`
- Modify: `backend/app/cli.py`
- Test: `backend/tests/test_cli.py`

- [ ] **Step 1: Write the failing tests**

Append to `backend/tests/test_cli.py`:

```python
def test_snapshot_copies_every_row_and_reports_an_intact_chain(cli_db, tmp_path, capsys):
    cli.main(["create-user", "--email", EMAIL, "--role", "admin"])
    cli.main(["create-user", "--email", "rev@lab.example", "--role", "reviewer"])
    capsys.readouterr()
    target = tmp_path / "copy.db"

    assert cli.main(["snapshot", "--to", str(target)]) == 0

    assert "intact: 2 entries" in capsys.readouterr().out
    copy = sessionmaker(bind=make_engine(f"sqlite:///{target}"))()
    assert [row.action for row in copy.scalars(select(AuditLogORM).order_by(AuditLogORM.seq))] == [
        "user.create",
        "user.create",
    ]
    assert auth_service.find_user(copy, "rev@lab.example") is not None
    copy.close()


def test_snapshot_refuses_to_overwrite_a_file(cli_db, tmp_path, capsys):
    target = tmp_path / "copy.db"
    target.write_text("keep me")

    assert cli.main(["snapshot", "--to", str(target)]) == 1

    assert target.read_text() == "keep me"
    assert "already exists" in capsys.readouterr().err


def test_snapshot_of_a_tampered_log_reports_the_broken_chain(cli_db, tmp_path, capsys):
    cli.main(["create-user", "--email", EMAIL, "--role", "admin"])
    with cli_db() as db:
        db.execute(text("UPDATE audit_log SET actor_email = 'someone-else' WHERE seq = 1"))
        db.commit()
    capsys.readouterr()

    assert cli.main(["snapshot", "--to", str(tmp_path / "copy.db")]) == 2
    assert "BROKEN at seq 1" in capsys.readouterr().out


def test_a_snapshot_taken_during_writes_has_an_intact_chain(cli_db, tmp_path):
    stop = threading.Event()

    def keep_writing() -> None:
        index = 0
        while not stop.is_set():
            with cli_db() as db:
                audit_service.record(db, audit_service.CLI_ACTOR, "test.write", details={"index": index})
                db.commit()
            index += 1

    writer = threading.Thread(target=keep_writing)
    writer.start()
    try:
        time.sleep(0.2)
        with cli_db() as db:
            create_snapshot(db.get_bind(), tmp_path / "copy.db")
    finally:
        stop.set()
        writer.join()

    copy = sessionmaker(bind=make_engine(f"sqlite:///{tmp_path / 'copy.db'}"))()
    report = audit_service.verify_chain(copy)
    copy.close()
    assert report.problem is None
    assert report.checked > 0
```

Add to the imports at the top of the file:

```python
import threading
import time

from app.audit import service as audit_service
from app.db.snapshot import create_snapshot
```

- [ ] **Step 2: Run them to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_cli.py -q`
Expected: collection error `No module named 'app.db.snapshot'`.

- [ ] **Step 3: Write the snapshot function**

`backend/app/db/snapshot.py`:

```python
import sqlite3
from pathlib import Path

from sqlalchemy import Engine


def create_snapshot(engine: Engine, target: Path) -> None:
    """Copies the database to target with SQLite's backup API. engine.begin()
    issues BEGIN IMMEDIATE (see app.db.session), so no request can write
    while the copy is taken, and the copy is one point in time."""
    with engine.begin() as connection:
        source = connection.connection.driver_connection
        destination = sqlite3.connect(target)
        try:
            source.backup(destination)
        finally:
            destination.close()
```

- [ ] **Step 4: Add the command, sharing the report with `verify-audit`**

In `backend/app/cli.py`, add `from pathlib import Path` to the imports, together with:

```python
from sqlalchemy.orm import sessionmaker

from app.db.session import make_engine
from app.db.snapshot import create_snapshot
```

Replace `verify_audit` with:

```python
def _report_chain(report: audit.ChainReport) -> int:
    if report.problem is not None:
        print(f"Audit log BROKEN at seq {report.problem_seq}: {report.problem}")
        print(f"The {report.checked} entries before it are intact.")
        return 2
    print(f"Audit log intact: {report.checked} entries.")
    if report.head_seq is not None:
        print(f"Latest entry: seq {report.head_seq}, hash {report.head_hash}")
        print("Keep this line somewhere outside the server: it is how a truncated log is noticed.")
    return 0


def verify_audit(db: Session, _args: argparse.Namespace) -> int:
    return _report_chain(audit.verify_chain(db))


def snapshot(db: Session, args: argparse.Namespace) -> int:
    target = Path(args.to)
    if target.exists():
        print(f"{target} already exists; a snapshot never overwrites a file.", file=sys.stderr)
        return 1
    create_snapshot(db.get_bind(), target)
    # The copy, not the live file, is what gets uploaded, so the copy is what is checked.
    with sessionmaker(bind=make_engine(f"sqlite:///{target}"))() as copy:
        return _report_chain(audit.verify_chain(copy))
```

Add `"snapshot": snapshot,` to `COMMANDS`, and in `main()` after `commands.add_parser("verify-audit")`:

```python
    commands.add_parser("snapshot").add_argument("--to", required=True)
```

Update the module docstring's example list with `python -m app.cli snapshot --to /backups/triage.db`.

- [ ] **Step 5: Run the tests**

Run: `.venv/bin/python -m pytest tests/test_cli.py -q`
Expected: all pass.

- [ ] **Step 6: Record what the concurrency test does and does not prove**

SQLite's backup API restarts a copy when the source changes, so a copy without the lock would also be a point in time, and the concurrency test would pass either way. The test guards against a copy that is not consistent; it does not prove the lock. The lock is kept because it lets the copy finish in one pass under constant writes instead of restarting. Note this in the commit message rather than doing a revert check that cannot fail.

- [ ] **Step 7: Run the suite and commit**

Run: `.venv/bin/python -m pytest -q`
Expected: 333 passed.

```bash
git add backend/app/db/snapshot.py backend/app/cli.py backend/tests/test_cli.py
git commit -m "Add a snapshot command that copies the database under the write lock and checks the copy's audit chain"
```

---

### Task 2: The backup container

**Files:**
- Create: `backup/Dockerfile`, `backup/restic-env.sh`, `backup/run.sh`, `backup/restore.sh`, `backup/healthcheck.py`, `backup/ssh/.gitkeep`, `.dockerignore`
- Modify: `docker-compose.yml`, `.gitignore`

- [ ] **Step 1: Image**

`.dockerignore`:

```text
.git
frontend
docs
sample_data
backend/.venv
**/__pycache__
**/*.db
.env
backup/ssh
proxy/certs
```

`backup/Dockerfile`:

```dockerfile
FROM restic/restic:0.19.1 AS restic

# The backend's code and dependencies, so the backup can run the app's
# snapshot and verify-audit commands, plus restic and ssh for the upload.
FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends openssh-client \
    && rm -rf /var/lib/apt/lists/*
COPY --from=restic /usr/bin/restic /usr/bin/restic

WORKDIR /app
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
COPY backup/restic-env.sh backup/run.sh backup/restore.sh backup/healthcheck.py /backup/
RUN chmod +x /backup/run.sh /backup/restore.sh

CMD ["/backup/run.sh"]
```

- [ ] **Step 2: Scripts**

`backup/restic-env.sh`:

```sh
# Sourced by run.sh and restore.sh. The key and the storage's host key come
# from ./backup/ssh; StrictHostKeyChecking=yes means an unknown or changed
# host key stops the backup instead of being trusted.
export RESTIC_REPOSITORY="${RESTIC_REPOSITORY:?Set RESTIC_REPOSITORY in .env (see README)}"
export RESTIC_PASSWORD="${RESTIC_PASSWORD:?Set RESTIC_PASSWORD in .env (see README)}"
SFTP_ARGS="-i /ssh/id_ed25519 -o UserKnownHostsFile=/ssh/known_hosts -o StrictHostKeyChecking=yes -o ServerAliveInterval=60 -o ServerAliveCountMax=240"

run_restic() {
    restic -o sftp.args="$SFTP_ARGS" "$@"
}
```

`backup/run.sh`:

```sh
#!/bin/sh
# One backup cycle at start-up, then one every hour. A failed step ends the
# cycle without updating the heartbeat, so the health check turns unhealthy.
set -u
. /backup/restic-env.sh

LOCAL_DIR=/backups
KEEP_LOCAL=24
CHECK_EVERY_SECONDS=86400

cycle() {
    stamp=$(date -u +%Y%m%dT%H%M%SZ)
    file="$LOCAL_DIR/triage-$stamp.db"

    python -m app.cli snapshot --to "$file"
    status=$?
    if [ "$status" -eq 2 ]; then
        # A copy with a broken chain must not look like a restorable backup.
        rm -f "$file"
        echo "BACKUP REFUSED: audit chain broken (see above); nothing uploaded"
        return 1
    fi
    [ "$status" -eq 0 ] || return 1

    run_restic cat config >/dev/null 2>&1 || run_restic init || return 1
    # A fixed name inside the repository, so retention sees one series.
    run_restic backup --host triage --tag hourly --stdin --stdin-filename triage.db < "$file" || return 1
    run_restic forget --host triage --prune \
        --keep-hourly 24 --keep-daily 7 --keep-weekly 4 --keep-monthly 6 || return 1

    ls -1t "$LOCAL_DIR"/triage-*.db | tail -n +$((KEEP_LOCAL + 1)) | while read -r old; do rm -f "$old"; done

    now=$(date -u +%s)
    last_check=$(cat "$LOCAL_DIR/.last-check" 2>/dev/null || echo 0)
    if [ $((now - last_check)) -ge "$CHECK_EVERY_SECONDS" ]; then
        run_restic check || return 1
        echo "$now" > "$LOCAL_DIR/.last-check"
    fi

    echo "$now" > "$LOCAL_DIR/.last-success"
    if [ -n "${BACKUP_PING_URL:-}" ]; then
        python -c "import sys, urllib.request; urllib.request.urlopen(sys.argv[1], timeout=10)" "$BACKUP_PING_URL" \
            || echo "Backup succeeded, but the ping to BACKUP_PING_URL failed"
    fi
    echo "Backup succeeded: $file"
}

while true; do
    cycle || echo "BACKUP FAILED at $(date -u +%Y-%m-%dT%H:%M:%SZ)"
    sleep 3600
done
```

`backup/restore.sh`:

```sh
#!/bin/sh
# Usage (backend and backup stopped):
#   docker compose run --rm backup /backup/restore.sh latest
#   docker compose run --rm backup /backup/restore.sh <snapshot id>
#   docker compose run --rm backup /backup/restore.sh /backups/triage-<time>.db
set -eu
. /backup/restic-env.sh
source="${1:?Usage: restore.sh <latest | snapshot id | /backups/file.db>}"

if python -c "import urllib.request; urllib.request.urlopen('http://backend:8000/health', timeout=3)" 2>/dev/null; then
    echo "The backend is running. Stop it first: docker compose stop backend backup"
    exit 1
fi

live="${DATABASE_URL#sqlite:///}"
work=$(mktemp -d)
case "$source" in
    /*) cp "$source" "$work/restored.db" ;;
    *) run_restic dump "$source" /triage.db > "$work/restored.db" ;;
esac

if ! DATABASE_URL="sqlite:///$work/restored.db" python -m app.cli verify-audit; then
    echo "RESTORE STOPPED: the copy's audit chain is broken. Nothing was changed."
    exit 2
fi

stamp=$(date -u +%Y%m%dT%H%M%SZ)
if [ -e "$live" ]; then
    mv "$live" "$live.before-restore-$stamp"
    echo "The previous database was kept as $live.before-restore-$stamp"
fi
cp "$work/restored.db" "$live"
rm -rf "$work"
echo "Restored. Start the app again: docker compose up -d"
```

`backup/healthcheck.py`:

```python
import os
import sys
import time
from pathlib import Path

heartbeat = Path("/backups/.last-success")
max_age = int(os.environ.get("BACKUP_MAX_AGE_SECONDS", "7200"))
fresh = heartbeat.exists() and time.time() - int(heartbeat.read_text()) < max_age
sys.exit(0 if fresh else 1)
```

Create an empty `backup/ssh/.gitkeep`, and append to `.gitignore`:

```text
backup/ssh/*
!backup/ssh/.gitkeep
```

- [ ] **Step 3: Compose service**

In `docker-compose.yml`, add before `volumes:`:

```yaml
  backup:
    build:
      context: .
      dockerfile: backup/Dockerfile
    # No depends_on: `docker compose run backup restore.sh` must not start the backend.
    environment:
      - DATABASE_URL=sqlite:////app/data/corrected_result_impact_triage.db
      - RESTIC_REPOSITORY=${RESTIC_REPOSITORY:?Set RESTIC_REPOSITORY in .env (see README)}
      - RESTIC_PASSWORD=${RESTIC_PASSWORD:?Set RESTIC_PASSWORD in .env (see README)}
      - BACKUP_PING_URL=${BACKUP_PING_URL:-}
      - BACKUP_MAX_AGE_SECONDS=${BACKUP_MAX_AGE_SECONDS:-7200}
    volumes:
      # Read-write: SQLite's backup API takes a lock on the live database.
      - backend_data:/app/data
      - local_backups:/backups
      - ./backup/ssh:/ssh:ro
    healthcheck:
      test: ["CMD", "python", "/backup/healthcheck.py"]
      interval: 5m
      start_period: 10m
```

and add `local_backups:` under `volumes:`.

Because the backend and backup both need `.env` values, `RESTIC_*` are now required for every `docker compose up`, including local runs. README (Task 4) says so.

- [ ] **Step 4: Check it builds and parses**

```bash
SITE_ADDRESS=localhost TOTP_ENCRYPTION_KEY=x RESTIC_REPOSITORY=/tmp/r RESTIC_PASSWORD=x docker compose config --quiet && echo ok
docker build -q -f backup/Dockerfile . && echo built
```

Expected: `ok`, then an image id and `built`. The build context stays small; if it reports hundreds of MB, `.dockerignore` is wrong.

- [ ] **Step 5: Commit**

```bash
git add backup .dockerignore docker-compose.yml .gitignore
git commit -m "Back up the database hourly with restic, refusing copies whose audit chain is broken"
```

---

### Task 3: Dry run with a stand-in SFTP server

Nothing here is committed unless a fix is needed. A fix is committed in the real repo and the dry run repeated.

- [ ] **Step 1: Clean clone, SSH key and a local SFTP server**

```bash
D="$TMPDIR/backup-dry-run"; rm -rf "$D" && git clone -q --branch sqlite-backups ~/corrected-result-impact-triage "$D" && cd "$D"
ssh-keygen -q -t ed25519 -N '' -f backup/ssh/id_ed25519
cat > compose.dry-run.yml <<'YAML'
services:
  sftp:
    image: atmoz/sftp:alpine
    command: box::1001
    volumes:
      - ./backup/ssh/id_ed25519.pub:/home/box/.ssh/keys/id_ed25519.pub:ro
YAML
cat > .env <<EOF
TOTP_ENCRYPTION_KEY=$(python3 -c 'import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())')
SITE_ADDRESS=localhost
TLS_MODE=internal
RESTIC_REPOSITORY=sftp://box@sftp:22/upload/triage
RESTIC_PASSWORD=dry-run-password-$(date +%s)
EOF
docker compose -f docker-compose.yml -f compose.dry-run.yml up -d sftp
sleep 3
docker compose -f docker-compose.yml -f compose.dry-run.yml run --rm --no-deps --entrypoint sh backup \
  -c 'ssh-keyscan -p 22 sftp 2>/dev/null' > backup/ssh/known_hosts
```

`atmoz/sftp` jails the user; the writable directory is `upload`. If it needs a different layout, adjust `RESTIC_REPOSITORY` and note it. The Storage Box path in the README stays `triage`.

- [ ] **Step 2: Seed and run a cycle**

```bash
C="docker compose -f docker-compose.yml -f compose.dry-run.yml"
$C up --build -d
$C exec backend python -m app.cli create-user --email admin@lab.example --role admin
```

Sign in once in the browser (as in the TLS dry run) or set the admin up directly for the test:

```bash
$C exec -T backend python -c "
from app.db.session import SessionLocal
from app.auth import service
db = SessionLocal(); user = service.find_user(db, 'admin@lab.example'); user.must_change_password = False; db.commit()"
export TRIAGE_API_TOKEN=$($C exec -T backend python -m app.cli issue-token --email admin@lab.example)
python3 scripts/seed_demo_incident.py http://127.0.0.1:8000 potassium_calibration_demo
$C restart backup && sleep 20 && $C logs backup | tail -15
```

Expected: `Audit log intact: …`, restic output, and `Backup succeeded: /backups/triage-….db`.

- [ ] **Step 3: The repository is encrypted and consistent**

```bash
$C exec backup sh -c '. /backup/restic-env.sh && run_restic snapshots && run_restic check'
$C exec sftp sh -c 'grep -rl "POTASSIUM-CALIBRATION-DEMO" /home/box/upload/triage || echo "no plaintext found"'
$C exec backup python /backup/healthcheck.py && echo healthy
```

Expected: one snapshot tagged `hourly` for host `triage`, `no errors were found`, `no plaintext found`, `healthy`.

- [ ] **Step 4: Full restore**

```bash
BEFORE=$($C exec -T backend python -c "import sqlite3; print(sqlite3.connect('/app/data/corrected_result_impact_triage.db').execute('select count(*) from historical_cases').fetchone()[0])")
$C stop backend backup
$C run --rm --no-deps --entrypoint sh backup -c 'rm -f /app/data/corrected_result_impact_triage.db'
$C run --rm --no-deps backup /backup/restore.sh latest
$C up -d
$C exec -T backend python -c "import sqlite3; print(sqlite3.connect('/app/data/corrected_result_impact_triage.db').execute('select count(*) from historical_cases').fetchone()[0])"
$C exec backend python -m app.cli verify-audit
```

Expected: the case count equals `$BEFORE` (1000), `verify-audit` reports intact, and signing in at `https://localhost` with the admin's password and a fresh TOTP code works. This proves the restored users, sessions and TOTP secrets are usable with the same `TOTP_ENCRYPTION_KEY`.

Also check that the restore refuses to run while the backend is up: with the stack running, `$C run --rm --no-deps backup /backup/restore.sh latest` must print "The backend is running" and exit `1`.

- [ ] **Step 5: A tampered log is not uploaded**

```bash
$C exec -T backend python -c "
import sqlite3; c = sqlite3.connect('/app/data/corrected_result_impact_triage.db')
c.execute(\"UPDATE audit_log SET actor_email = 'x' WHERE seq = 3\"); c.commit()"
$C restart backup && sleep 15 && $C logs backup | tail -6
$C exec backup sh -c '. /backup/restic-env.sh && run_restic snapshots --compact'
$C exec -e BACKUP_MAX_AGE_SECONDS=1 backup python /backup/healthcheck.py; echo "health exit=$?"
```

Expected:
- the log shows `BROKEN at seq 3` and `BACKUP REFUSED`;
- the snapshot list has not grown;
- no new local file remains;
- with the threshold at one second the health check exits `1`.

- [ ] **Step 6: Tear down**

```bash
$C down -v && cd .. && rm -rf "$D"
```

---

### Task 4: Documentation

**Files:**
- Modify: `README.md`, `docs/GATE_34_REPORT.md`

- [ ] **Step 1: README**

In `### Docker Compose`, extend the `.env` block with two lines and a sentence after it:

```text
RESTIC_REPOSITORY=/backups/restic-local
RESTIC_PASSWORD=$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')
```

"On your own machine, the backups go to a restic repository inside the local backup volume; on a server they go off-site (see Backups)."

Add a section after "Deploying the pilot on a VPS":

```markdown
### Backups

The `backup` service runs every hour. It takes a copy of the database under the same lock every write uses, checks the copy's audit chain, and only then uploads it with restic: encrypted on the server, to storage in the EU. A copy whose audit chain is broken is never uploaded. Retention: 24 hourly, 7 daily, 4 weekly, 6 monthly. The newest 24 copies also stay on the server in the `local_backups` volume, and `restic check` verifies the repository once a day.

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
```

- [ ] **Step 2: Gate report addendum**

Append to `docs/GATE_34_REPORT.md` §6:

```markdown
- **Backups (added afterwards).** The database is copied hourly under the write lock, the copy's audit chain is checked, and it is uploaded encrypted with restic to EU storage, with a restore tested end to end in a dry run (all 1,000 cases back, chain intact, sign-in with the existing two-factor setup). A tampered log is refused and not uploaded. The backup holds the same data as the server, so whoever holds `RESTIC_PASSWORD` can read everything.
```

- [ ] **Step 3: Commit**

```bash
git add README.md docs/GATE_34_REPORT.md
git commit -m "Document backup setup, health checks and the restore procedure"
```

Then run the backend suite once more and follow superpowers:finishing-a-development-branch.
