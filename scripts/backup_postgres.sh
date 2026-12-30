#!/usr/bin/env bash
set -euo pipefail

if [[ -z "${DATABASE_URL:-}" ]]; then
  echo "DATABASE_URL is required." >&2
  exit 1
fi

OUT="${1:-nexora-smm-$(date -u +%Y%m%dT%H%M%SZ).dump}"
command -v pg_dump >/dev/null 2>&1 || { echo "pg_dump is not installed." >&2; exit 1; }
pg_dump --format=custom --no-owner --file="$OUT" "$DATABASE_URL"
echo "Database backup written to: $OUT"
