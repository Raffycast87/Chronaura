#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN="$ROOT/src/chronaura_fake"
TMP="$(mktemp -d)"
PID=
stop_engine(){
  [[ -n "$PID" ]] || return 0
  kill -INT "$PID" 2>/dev/null || true
  for _ in $(seq 1 40); do kill -0 "$PID" 2>/dev/null || { wait "$PID" 2>/dev/null || true; PID=; return 0; }; sleep 0.1; done
  kill -TERM "$PID" 2>/dev/null || true
  for _ in $(seq 1 20); do kill -0 "$PID" 2>/dev/null || { wait "$PID" 2>/dev/null || true; PID=; return 0; }; sleep 0.1; done
  kill -KILL "$PID" 2>/dev/null || true
  wait "$PID" 2>/dev/null || true
  PID=
}
cleanup(){ stop_engine; rm -rf "$TMP"; }
trap cleanup EXIT
cat > "$TMP/engine.conf" <<EOF2
path_mode = fir
capture_rate = 44100
capture_match = Sound Blaster, X-Fi
capture_dev = 1
playback_match = E30
playback_dev = 0
filter = $ROOT/filters/x8_lin_1024.caf
filter_dir = $ROOT/filters
trusted_filter_root = $ROOT/filters
output_mode = pcm
dsd_modulator = NoiseLoop-5
gain_db = -6
bits = 24
dither = on
eq = off
drift = off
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
analyzer_mode = off
status_file = $TMP/status.json
control_file = $TMP/control
EOF2
export CHRONAURA_CARDS_FILE="$ROOT/tests/cards/porte_scambiate.txt" FAKE_RATE_MAX=1000000 FAKE_OUT="$TMP/output.raw"
"$BIN" --config "$TMP/engine.conf" >"$TMP/engine.log" 2>&1 & PID=$!
python3 - "$TMP/status.json" "$TMP/control" <<'PY'
import json, os, sys, time
status, control = sys.argv[1:]
def read_status():
    try:
        with open(status, encoding='utf-8') as f: return json.load(f)
    except (OSError, ValueError): return None
def wait_for(pred, label, timeout=6.0):
    deadline=time.monotonic()+timeout
    last=None
    while time.monotonic()<deadline:
        last=read_status()
        if last is not None and pred(last): return last
        time.sleep(.05)
    raise SystemExit(f'FAIL live dither: timeout {label}; last={last}')
# Wait for engine to be active with TPDF initially enabled.
s=wait_for(lambda x: x.get('dsp',{}).get('dither_enabled') is True, 'initial dither on')
assert s.get('startup',{}).get('dither') is True

def send(seq, value, expected):
    tmp=control+'.tmp'
    with open(tmp,'w',encoding='utf-8') as f:
        f.write(f'seq = {seq}\ncmd = dither\nvalue = {value}\n')
        f.flush(); os.fsync(f.fileno())
    os.replace(tmp,control)
    s=wait_for(lambda x: (x.get('control',{}).get('last_ack',{}).get('seq')==seq and x.get('dsp',{}).get('dither_enabled') is expected), f'ack/state seq {seq}')
    ack=s['control']['last_ack']
    assert ack.get('ok') is True, ack
    assert ack.get('code')=='applied', ack
    assert s.get('dsp',{}).get('dither_enabled') is expected, s.get('dsp')
    return ack

a1=send(1,'off',False)
a2=send(2,'on',True)
print('PASS live dither engine ACK:', a1['message'], '|', a2['message'])
PY
stop_engine
grep -q 'arresto pulito' "$TMP/engine.log" || { cat "$TMP/engine.log"; echo 'FAIL live dither: engine stop not clean (shutdown timed out or forced)' >&2; exit 1; }
[[ -s "$TMP/output.raw" ]] || { cat "$TMP/engine.log"; echo 'FAIL live dither: no fake ALSA output' >&2; exit 1; }
grep -q 'xrun uscita 0' "$TMP/engine.log" || { cat "$TMP/engine.log"; echo 'FAIL live dither: output XRUN' >&2; exit 1; }
echo 'PASS live dither control: engine applied OFF/ON at block boundaries; ACK verified; fake ALSA stop clean'
