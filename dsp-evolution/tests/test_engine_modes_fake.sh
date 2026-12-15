#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN="$ROOT/src/chronaura_fake"
TMP="$(mktemp -d)"
ENGINE_TEST_SECONDS="${ENGINE_TEST_SECONDS:-1}"
trap 'rm -rf "$TMP"' EXIT
cat > "$TMP/base.conf" <<EOF2
capture_match = Sound Blaster, X-Fi
capture_dev = 1
playback_match = E30
playback_dev = 0
filter = $ROOT/filters/x8_lin_1024.caf
filter_dir = $ROOT/filters
trusted_filter_root = $ROOT/filters
gain_db = -6.0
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
EOF2
run_mode() {
  local mode="$1" profile="$2" out="$3" filter_name="${4:-x8_lin_1024.caf}"
  local cfg="$TMP/${mode}.conf" rc=0
  rm -f "$out"
  cp "$TMP/base.conf" "$cfg"
  sed -i "s|^filter = .*|filter = $ROOT/filters/$filter_name|" "$cfg"
  printf 'output_mode = %s\ndsd_modulator = %s\n' "$mode" "$profile" >> "$cfg"
  export CHRONAURA_CARDS_FILE="$ROOT/tests/cards/porte_scambiate.txt" FAKE_OUT="$out"
  export FAKE_RATE_MAX=1000000 FAKE_PLAY_PPM="${FAKE_PLAY_PPM:-0}" FAKE_CAP_PPM="${FAKE_CAP_PPM:-0}"
  timeout --signal=INT --kill-after=3 "$ENGINE_TEST_SECONDS" "$BIN" --config "$cfg" >"$TMP/$mode.log" 2>&1 || rc=$?
  if [[ ! -s "$out" ]]; then cat "$TMP/$mode.log"; echo "FAIL: nessun campione scritto per $mode/$profile/$filter_name" >&2; return 1; fi
  grep -q 'arresto pulito (underrun ingresso 0, xrun uscita 0, xrun cattura 0' "$TMP/$mode.log" || { cat "$TMP/$mode.log"; echo "FAIL: errore/xrun in $mode/$profile/$filter_name" >&2; return 1; }
  if [[ "$mode" == "dsd256" ]]; then
    python3 - "$out" "$profile/$filter_name" <<'PYTEST'
import sys
p=open(sys.argv[1],'rb').read(); label=sys.argv[2]
assert len(p)%8==0, f"{label}: DoP misaligned {len(p)}"
n=len(p)//8
assert n>1000, f"{label}: too few frames {n}"
for i in range(min(n,20000)):
    m=0x05 if i%2==0 else 0xfa
    assert p[8*i+3]==m and p[8*i+7]==m, (label,i,p[8*i+3],p[8*i+7],m)
    assert p[8*i]==0 and p[8*i+4]==0
assert any(p[8*i+1:8*i+3] != b'\xaa\xaa' or p[8*i+5:8*i+7] != b'\xaa\xaa' for i in range(min(n,20000),n)), f"{label}: DSD payload invariant"
print(f"PASS fake ALSA DoP256 {label}: {n} stereo frames, markers/padding valid, zero xrun")
PYTEST
  else
    python3 - "$out" <<'PYTEST'
import sys
p=open(sys.argv[1],'rb').read(); assert len(p)%8==0 and len(p)>1000
print(f"PASS fake ALSA PCM S32_LE: {len(p)//8} stereo frames, zero xrun")
PYTEST
  fi
  rm -f "$out"
}
for filter_name in x8_lin_1024.caf x16_lin_2048.caf x16_min_2048.caf; do
  for profile in ca.ref.05 ca.temporal.07 ca.dynamic.05 ca.multistage.32 ca.feedback.05; do
    run_mode dsd256 "$profile" "$TMP/current.raw" "$filter_name"
  done
done
