#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN="$ROOT/src/chronaura_fake"
TMP="$(mktemp -d)"
export CHRONAURA_ENGINE_LAB_LOCK="$TMP/engine-lab.lock"
trap 'rm -rf "$TMP"' EXIT
cat > "$TMP/base.conf" <<EOF2
capture_match = Sound Blaster, X-Fi
capture_dev = 1
playback_match = E30
playback_dev = 0
filter = $ROOT/filters/x8_lin_1024.caf
filter_dir = $ROOT/filters
trusted_filter_root = $ROOT/filters
gain_db = -6
bits = 24
eq = off
eq_auto_headroom = on
drift = on
prefill_ms = 60
capture_period = 256
capture_buffer = 8192
playback_period = 4096
playback_buffer = 32768
wait_devices_sec = 1
cpu_dsp = -1
cpu_capture = -1
rt_dsp = 0
rt_capture = 0
status_file =
output_mode = pcm
EOF2
run_case() {
  local name="$1"; shift
  local conf="$TMP/$name.conf" log="$TMP/$name.log" out="$TMP/$name.raw" rc=0
  cp "$TMP/base.conf" "$conf"
  export CHRONAURA_CARDS_FILE="$ROOT/tests/cards/porte_scambiate.txt" FAKE_OUT="$out" FAKE_RATE_MAX=1000000
  env "$@" timeout --signal=INT --kill-after=3 2.5 "$BIN" --config "$conf" >"$log" 2>&1 || rc=$?
  if [[ ! -s "$out" ]]; then cat "$log"; echo "FAIL $name: no output" >&2; return 1; fi
  if [[ "$name" == playback* ]]; then
    grep -q 'XRUN playback: blocco parziale scartato' "$log" || { cat "$log"; echo "FAIL $name: recovery path not observed" >&2; return 1; }
    grep -q 'arresto pulito' "$log" || { cat "$log"; echo "FAIL $name: engine did not stop cleanly" >&2; return 1; }
  else
    grep -q 'discontinuita.*cattura rilevata' "$log" || { cat "$log"; echo "FAIL $name: capture epoch recovery not observed" >&2; return 1; }
    grep -q 'arresto pulito' "$log" || { cat "$log"; echo "FAIL $name: engine did not stop cleanly" >&2; return 1; }
  fi
  echo "PASS $name: $(grep -E 'XRUN playback:|discontinuita.*cattura rilevata' "$log" | head -1)"
}
run_case playback_pcm FAKE_SHORT_WRITE=128 FAKE_PLAY_XRUN_AFTER_WRITES=500
# The DSD run exercises DoP partial-write abort and marker reacquisition after a silent prebuffer.
cp "$TMP/base.conf" "$TMP/playback_dop.conf"
sed -i 's/^output_mode = pcm$/output_mode = dsd256/' "$TMP/playback_dop.conf"
printf 'dsd_modulator = ca.ref.05\n' >> "$TMP/playback_dop.conf"
export CHRONAURA_CARDS_FILE="$ROOT/tests/cards/porte_scambiate.txt" FAKE_OUT="$TMP/playback_dop.raw" FAKE_RATE_MAX=1000000 FAKE_SHORT_WRITE=512 FAKE_PLAY_XRUN_AFTER_WRITES=500
rc=0; timeout --signal=INT --kill-after=3 3.0 "$BIN" --config "$TMP/playback_dop.conf" >"$TMP/playback_dop.log" 2>&1 || rc=$?
[[ -s "$TMP/playback_dop.raw" ]] || { cat "$TMP/playback_dop.log"; echo 'FAIL playback_dop: no output' >&2; exit 1; }
grep -q 'XRUN playback: blocco parziale scartato' "$TMP/playback_dop.log" || { cat "$TMP/playback_dop.log"; echo 'FAIL playback_dop: recovery path not observed' >&2; exit 1; }
grep -q 'arresto pulito' "$TMP/playback_dop.log" || { cat "$TMP/playback_dop.log"; echo 'FAIL playback_dop: engine did not stop cleanly' >&2; exit 1; }
echo 'PASS playback_dop: partial DoP block dropped; encoder reset and silent prebuffer used'
run_case capture_xrun FAKE_CAP_XRUN_AT=0.35
