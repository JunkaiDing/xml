#!/usr/bin/env bash
# Usage: export.sh [-v] /path/to/xml
set -euo pipefail

usage() { echo "Usage: $0 [-v] /path/to/xml" >&2; exit 1; }

verbose=""
xml_path=""
for arg in "$@"; do
  case "$arg" in
    -v) verbose="-v" ;;
    -*) usage ;;
    *)  [ -z "$xml_path" ] || usage; xml_path="$arg" ;;
  esac
done
[ -n "$xml_path" ] || usage
[ -f "$xml_path" ] || { echo "Error: file not found: $xml_path" >&2; exit 1; }

abs_path="$(cd "$(dirname "$xml_path")" && pwd)/$(basename "$xml_path")"
cd "$(dirname "$0")"

# Stop Git Bash on Windows from rewriting the container path.
export MSYS_NO_PATHCONV=1
export COMPOSE_PROGRESS=quiet

docker compose build -q app >/dev/null
docker compose up -d --wait redis >/dev/null 2>&1
docker compose run --rm --quiet-pull \
  -v "$abs_path:/data/config.xml:ro" \
  app $verbose /data/config.xml
