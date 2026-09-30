#!/usr/bin/env bash
# Builds what a lab needs to install a tagged version on a server without
# internet access (docs/PILOT_DEPLOYMENT_CHECKLIST.md, section 2):
#
#   dist/triage-<ref>/triage-<ref>.tar.gz          the code, unpacks to triage/
#   dist/triage-<ref>/triage-images-<ref>.tar.gz   every image, for `docker load`
#   dist/triage-<ref>/SHA256SUMS
#
#     scripts/build_offline_bundle.sh pilot-1
#
# Needs Docker and internet access on this machine only. On a Mac with Apple
# silicon, turn on "Use Rosetta for x86_64/amd64 emulation" in Docker Desktop:
# under the default QEMU emulation `next build` crashes with a segfault.
set -euo pipefail

ref="${1:?usage: scripts/build_offline_bundle.sh <git tag, e.g. pilot-1>}"
# Lab servers are x86-64; a Mac with Apple silicon would otherwise build arm64
# images that won't start there.
platform=linux/amd64

repo_root="$(cd "$(dirname "$0")/.." && pwd)"
out_dir="$repo_root/dist/triage-$ref"
work_dir="$(mktemp -d)"
trap 'rm -rf "$work_dir"' EXIT

rm -rf "$out_dir"
mkdir -p "$out_dir"

echo "Archiving $ref..."
git -C "$repo_root" archive --format=tar.gz --prefix=triage/ -o "$out_dir/triage-$ref.tar.gz" "$ref"
tar -xzf "$out_dir/triage-$ref.tar.gz" -C "$work_dir"
cd "$work_dir/triage"

# Compose won't read the file without these. Nothing from .env ends up in an image.
cat > .env <<EOF
TOTP_ENCRYPTION_KEY=build-only
SITE_ADDRESS=build-only
RESTIC_REPOSITORY=build-only
RESTIC_PASSWORD=build-only
EOF

echo "Building images for $platform..."
DOCKER_DEFAULT_PLATFORM=$platform docker compose build --pull
images="$(docker compose config --images | sort)"
for image in $images; do
  case "$image" in
    triage-*) ;;
    *) docker pull --quiet --platform "$platform" "$image" >/dev/null ;;
  esac
done

for image in $images; do
  architecture="$(docker image inspect --platform "$platform" --format '{{.Os}}/{{.Architecture}}' "$image")"
  if [ "$architecture" != "$platform" ]; then
    echo "$image is $architecture, expected $platform" >&2
    exit 1
  fi
done

echo "Saving images..."
# --platform: pulled images can hold several platforms; ship only the server's.
# shellcheck disable=SC2086 # one argument per image
docker save --platform "$platform" $images | gzip > "$out_dir/triage-images-$ref.tar.gz"

cd "$out_dir"
shasum -a 256 "triage-$ref.tar.gz" "triage-images-$ref.tar.gz" > SHA256SUMS

echo
echo "Done: $out_dir"
ls -lh "$out_dir"
