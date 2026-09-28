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

# At start-up the backend may still be running its migrations. Wait for it
# (at most five minutes), so the first cycle does not fail and leave the
# container unhealthy until the next hour; after that, back up regardless.
waited=0
until python -c "import urllib.request; urllib.request.urlopen('http://backend:8000/health', timeout=3)" 2>/dev/null \
    || [ "$waited" -ge 300 ]; do
    sleep 5
    waited=$((waited + 5))
done

while true; do
    cycle || echo "BACKUP FAILED at $(date -u +%Y-%m-%dT%H:%M:%SZ)"
    sleep 3600
done
