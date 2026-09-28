# Sourced by run.sh and restore.sh. The key and the storage's host key come
# from ./backup/ssh; StrictHostKeyChecking=yes means an unknown or changed
# host key stops the backup instead of being trusted.
export RESTIC_REPOSITORY="${RESTIC_REPOSITORY:?Set RESTIC_REPOSITORY in .env (see README)}"
export RESTIC_PASSWORD="${RESTIC_PASSWORD:?Set RESTIC_PASSWORD in .env (see README)}"
SFTP_ARGS="-i /ssh/id_ed25519 -o UserKnownHostsFile=/ssh/known_hosts -o StrictHostKeyChecking=yes -o ServerAliveInterval=60 -o ServerAliveCountMax=240"

run_restic() {
    restic -o sftp.args="$SFTP_ARGS" "$@"
}
