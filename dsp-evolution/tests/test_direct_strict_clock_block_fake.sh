#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN="$ROOT/src/chronaura_fake"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
export CHRONAURA_ENGINE_LAB_LOCK="$TMP/engine-lab.lock"
cat > "$TMP/direct.conf" <<EOF
path_mode = direct
capture_rate = 44100
capture_match = Sound Blaster, X-Fi
capture_dev = 1
playback_match = E30
playback_dev = 0
output_mode = pcm
direct_asrc = off
prefill_ms = 60
capture_period = 256
capture_buffer = 8192
playback_period = 256
playback_buffer = 8192
wait_devices_sec = 1
cpu_dsp = -1
cpu_capture = -1
rt_dsp = 0
rt_capture = 0
status_file =
EOF
export CHRONAURA_CARDS_FILE="$ROOT/tests/cards/porte_scambiate.txt" FAKE_OUT="$TMP/out.raw" FAKE_RATE_MAX=192000
set +e
"$BIN" --config "$TMP/direct.conf" >"$TMP/engine.log" 2>&1
rc=$?
set -e
cat "$TMP/engine.log"
[[ $rc -eq 78 ]] || { echo "FAIL: unknown clock must block strict Direct, exit=$rc" >&2; exit 1; }
grep -q 'clock-domain relationship is unknown' "$TMP/engine.log"
grep -q 'Direct ASRC is not implemented in the runtime' "$TMP/engine.log"
[[ ! -s "$TMP/out.raw" ]] || { echo 'FAIL: strict Direct wrote samples despite unknown clock' >&2; exit 1; }
echo 'PASS strict Direct fail-closed with equal nominal rate and unknown clock domains'
