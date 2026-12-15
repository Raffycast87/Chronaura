#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN="$ROOT/src/chronaura_fake"
TMP="$(mktemp -d)"
export CHRONAURA_ENGINE_LAB_LOCK="$TMP/engine-lab.lock"
PID=""
cleanup(){
  if [[ -n "$PID" ]] && kill -0 "$PID" 2>/dev/null; then kill -INT "$PID" 2>/dev/null || true; wait "$PID" 2>/dev/null || true; fi
  rm -rf "$TMP"
}
trap cleanup EXIT
cat > "$TMP/direct.conf" <<EOF2
path_mode = direct
capture_rate = 44100
capture_match = Sound Blaster, X-Fi
capture_dev = 1
playback_match = E30
playback_dev = 0
output_mode = pcm
direct_eq = off
direct_asrc = off
direct_clock_monitor = true
prefill_ms = 60
capture_period = 256
capture_buffer = 8192
playback_period = 4096
playback_buffer = 32768
wait_devices_sec = 1
status_file = $TMP/status.json
EOF2
export CHRONAURA_CARDS_FILE="$ROOT/tests/cards/porte_scambiate.txt" FAKE_OUT="$TMP/out.raw" FAKE_RATE_MAX=192000
set +e
"$BIN" --config "$TMP/direct.conf" >"$TMP/engine.log" 2>&1
rc=$?
set -e
[[ $rc -eq 78 ]] || { cat "$TMP/engine.log"; echo "FAIL expected strict clock-domain refusal (78), got $rc" >&2; exit 1; }
grep -q 'clock-domain relationship is unknown: fail-closed; Direct ASRC is not implemented in the runtime' "$TMP/engine.log" || { cat "$TMP/engine.log"; echo 'FAIL clock monitor test did not fail closed' >&2; exit 1; }
[[ ! -s "$TMP/out.raw" ]] || { echo 'FAIL strict Direct emitted samples without shared-clock evidence' >&2; exit 1; }
echo 'PASS Direct clock monitor: unknown independent clock domains are rejected; no false bit-perfect/clock-integrity claim and no output'
