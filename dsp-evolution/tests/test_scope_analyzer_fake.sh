#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN="$ROOT/src/chronaura_fake"
TMP="$(mktemp -d)"
PID=
cleanup(){ [[ -n "$PID" ]] && kill -INT "$PID" 2>/dev/null || true; [[ -n "$PID" ]] && wait "$PID" 2>/dev/null || true; rm -rf "$TMP"; }
trap cleanup EXIT
cat > "$TMP/scope.conf" <<EOF
path_mode = direct
capture_rate = 44100
capture_match = Sound Blaster, X-Fi
capture_dev = 1
playback_match = E30
playback_dev = 0
output_mode = pcm
direct_eq = off
direct_asrc = off
direct_clock_monitor = on
prefill_ms = 60
capture_period = 256
capture_buffer = 8192
playback_period = 4096
playback_buffer = 32768
wait_devices_sec = 1
cpu_dsp = -1
cpu_capture = -1
cpu_control = -1
rt_dsp = 0
rt_capture = 0
analyzer_mode = scope
status_file = $TMP/status.json
control_file = $TMP/control
EOF
export CHRONAURA_CARDS_FILE="$ROOT/tests/cards/porte_scambiate.txt" FAKE_OUT="$TMP/out.raw" FAKE_RATE_MAX=192000
set +e
"$BIN" --config "$TMP/scope.conf" >"$TMP/engine.log" 2>&1
rc=$?
set -e
[[ $rc -eq 78 ]] || { cat "$TMP/engine.log"; echo "FAIL expected strict clock-domain refusal (78), got $rc" >&2; exit 1; }
grep -q 'clock-domain relationship is unknown: fail-closed' "$TMP/engine.log" || { cat "$TMP/engine.log"; echo 'FAIL scope test did not fail closed before analyzer start' >&2; exit 1; }
[[ ! -s "$TMP/out.raw" ]] || { echo 'FAIL scope mode emitted samples without shared-clock evidence' >&2; exit 1; }
echo 'PASS Direct scope gate: analyzer does not start on unqualified independent clocks; fail-closed policy preserved'
