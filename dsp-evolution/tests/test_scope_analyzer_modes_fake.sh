#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN="$ROOT/src/chronaura_fake"
TMP="$(mktemp -d)"
PID=
cleanup(){ [[ -n "$PID" ]] && kill -INT "$PID" 2>/dev/null || true; [[ -n "$PID" ]] && wait "$PID" 2>/dev/null || true; rm -rf "$TMP"; }
trap cleanup EXIT
run_case(){
  local mode="$1" filter="$2" expected_format="$3" expected_frames="$4"
  local cfg="$TMP/$mode.conf"
  cat > "$cfg" <<EOF2
path_mode = fir
capture_rate = 44100
capture_match = Sound Blaster, X-Fi
capture_dev = 1
playback_match = E30
playback_dev = 0
filter = $ROOT/filters/$filter
filter_dir = $ROOT/filters
trusted_filter_root = $ROOT/filters
output_mode = $mode
dsd_modulator = ca.ref.05
gain_db = -6
bits = 24
eq = off
drift = off
prefill_ms = 60
capture_period = 256
capture_buffer = 8192
playback_period = 4096
playback_buffer = 131072
wait_devices_sec = 1
cpu_dsp = auto
cpu_capture = auto
cpu_control = auto
rt_dsp = 0
rt_capture = 0
analyzer_mode = scope
status_file = $TMP/$mode.status.json
control_file = $TMP/$mode.control
EOF2
  export CHRONAURA_CARDS_FILE="$ROOT/tests/cards/porte_scambiate.txt" FAKE_RATE_MAX=1000000
  "$BIN" --config "$cfg" >"$TMP/$mode.log" 2>&1 & PID=$!
  for _ in $(seq 1 120); do [[ -s "$TMP/$mode.status.json.scope.json" ]] && break; sleep 0.05; done
  [[ -s "$TMP/$mode.status.json.scope.json" ]] || { cat "$TMP/$mode.log"; echo "FAIL Analyzer $mode: scope snapshot non prodotto" >&2; return 1; }
  cp "$TMP/$mode.status.json.scope.json" "$TMP/$mode.scope.json"
  for _ in $(seq 1 60); do
    if python3 - "$TMP/$mode.status.json" <<'PYTIMING'
import json,sys
try:
    d=json.load(open(sys.argv[1],encoding='utf-8'))
    raise SystemExit(0 if d.get('dsp',{}).get('timing',{}).get('window_blocks',0)>0 else 1)
except Exception:
    raise SystemExit(1)
PYTIMING
    then break; fi
    sleep 0.05
  done
  cp "$TMP/$mode.status.json" "$TMP/$mode.status-copy.json"
  kill -INT "$PID" 2>/dev/null || true; wait "$PID" || true; PID=
  python3 - "$TMP/$mode.scope.json" "$TMP/$mode.status-copy.json" "$mode" "$expected_format" "$expected_frames" <<'PYTEST'
import json,sys
scope=json.load(open(sys.argv[1],encoding='utf-8')); status=json.load(open(sys.argv[2],encoding='utf-8'))
mode,fmt,frames=sys.argv[3],sys.argv[4],int(sys.argv[5])
assert scope['mode']=='scope'
assert scope['input']['format']=='S16_LE' and scope['input']['frames']==256
out=scope['output']
assert out['format']==fmt, (mode,out['format'],fmt)
assert out['frames']==frames, (mode,out['frames'],frames)
assert scope['residual']['available'] is False
placement=status['startup']['thread_placement']
assert placement['state'] in ('applied_verified','applied_unverified','partial')
assert placement['profile']
for role in ('capture','dsp','control'):
    assert role in placement and 'affinity_state' in placement[role]
    assert isinstance(placement[role]['effective_cpu_ids'],list)
assert placement['isolation']['irq_affinity_state']=='not_modified_not_verified'
assert placement['note'].find('interrupt')>=0
timing=status['dsp']['timing']
for key in ('window_blocks','block_budget_ms','dsp_mean_ms','dsd_encode_pack_mean_ms','alsa_write_mean_ms','dsp_max_ms','dsd_encode_pack_max_ms','alsa_write_max_ms','compute_deadline_misses'):
    assert key in timing, f'missing runtime timing field: {key}'
assert timing['block_budget_ms'] > 0
if mode=='dsd256':
    assert out['samples_interleaved'] is None, 'DoP must not be drawn as PCM samples'
    assert out['modulator_input']['rate_hz']==352800 and out['modulator_input']['frames']==2048
    assert out['rate_hz']==705600 and out['source'].startswith('DoP256 transport')
    assert 'non e' in out['note'] or 'non è' in out['note']
else:
    assert isinstance(out['samples_interleaved'],list) and len(out['samples_interleaved'])==frames*2
    assert any(out['samples_interleaved'])
print(f'PASS Analyzer {mode}: input S16=256 frames; output={fmt}/{frames} frames; no fabricated residual/DoP waveform')
PYTEST
  grep -q 'arresto pulito' "$TMP/$mode.log" || { cat "$TMP/$mode.log"; echo "FAIL Analyzer $mode: stop non pulito" >&2; return 1; }
}
run_case pcm x8_lin_1024.caf S32_LE 2048
run_case dsd256 x8_lin_1024.caf DoP256 0
