#!/usr/bin/env bash
# Run the Wikidata import inside the catalog-service container.
#   bash scripts/import-wikidata.sh --max-per-language 20 --dry-run   # try it first
#   bash scripts/import-wikidata.sh                                   # te,hi,ta,en x 1250
#
# WIKIDATA_CONTACT (your email or a URL; Wikimedia's User-Agent policy requires one) is read
# from the root .env and passed to THIS command only: the long-running catalog-service never
# holds it. Only that one line is read; .env is not executed.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
CONTACT="$(grep -E '^WIKIDATA_CONTACT=' "$ROOT/.env" 2>/dev/null | head -n1 | cut -d= -f2- | tr -d '\r' || true)"
if [[ -z "$CONTACT" ]]; then
  echo "Add WIKIDATA_CONTACT=<your email or URL> to $ROOT/.env first (see .env.example)." >&2
  exit 1
fi

cd "$ROOT"
WIKIDATA_CONTACT="$CONTACT" docker compose exec -T -e WIKIDATA_CONTACT \
  catalog-service catalog import-wikidata "$@"
