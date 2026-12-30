#!/usr/bin/env bash
# Corrida diaria de producción: descarga + split + quality check estricto
# (+ extracción LLM, salvo que se pase --solo-descarga).
# Exit != 0 si el quality check encuentra fallas duras (ver data/quality/).
#
# Uso: scripts/daily.sh [YYYY-MM-DD] [flags extra de gaceta.cli]
#   scripts/daily.sh
#   scripts/daily.sh 2026-12-07 --solo-descarga
set -euo pipefail
cd "$(dirname "$0")/.."

FECHA="$(date +%F)"
if [[ $# -gt 0 && "$1" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]]; then
  FECHA="$1"
  shift
fi

exec uv run python -m gaceta.cli \
  --provincia nacion --provincia caba --provincia gba --provincia cordoba \
  --desde "$FECHA" --hasta "$FECHA" \
  --strict "$@"
