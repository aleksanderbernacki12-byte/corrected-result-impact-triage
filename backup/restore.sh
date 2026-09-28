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
