#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN="$ROOT/src/chronaura_fake"
TMP="$(mktemp -d)"
export CHRONAURA_ENGINE_LAB_LOCK="$TMP/engine-lab.lock"
trap 'rm -rf "$TMP"' EXIT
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
playback_period = 512
playback_buffer = 8192
wait_devices_sec = 1
cpu_dsp = -1
cpu_capture = -1
rt_dsp = 0
rt_capture = 0
status_file =
EOF2
export CHRONAURA_CARDS_FILE="$ROOT/tests/cards/porte_scambiate.txt" FAKE_OUT="$TMP/out.raw" FAKE_RATE_MAX=192000 FAKE_PLAY_RATE_DELTA=1
set +e
"$BIN" --config "$TMP/direct.conf" >"$TMP/engine.log" 2>&1
rc=$?
set -e
cat "$TMP/engine.log"
[[ $rc -eq 2 ]] || { echo "FAIL: mismatch rate should reject startup, exit=$rc" >&2; exit 1; }
grep -q 'ha negoziato 44101 Hz invece dei 44100 Hz richiesti' "$TMP/engine.log"
[[ ! -s "$TMP/out.raw" ]] || { echo 'FAIL: playback should not start with mismatched negotiated rate' >&2; exit 1; }
echo 'PASS Direct Path rejects ALSA negotiated output rate mismatch before audio starts'
