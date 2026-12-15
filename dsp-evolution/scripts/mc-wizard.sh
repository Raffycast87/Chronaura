#!/bin/sh
# MC-ASRC-01 wizard trigger: run after install and after every hardware
# configuration change. Usage:
#   mc-wizard.sh <mc-config.json> [stress-seconds] [report-out]
# Exit 0 = plan compatible/needs-verification; 2 = incompatible (Safety
# must block MC start with the wizard reason; Engine untouched).
set -eu
CFG="${1:?mc config JSON required}"
SECS="${2:-10}"
OUT="${3:-/run/chronaura-mc/wizard.json}"
DIR=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
mkdir -p "$(dirname "$OUT")" 2>/dev/null || true
exec python3 "$DIR/studio/mc_latency_wizard.py" --config "$CFG" \
    --stress-seconds "$SECS" --write-out "$OUT" \
    --write-benchmark "$(dirname "$OUT")/mc-benchmark.json"
