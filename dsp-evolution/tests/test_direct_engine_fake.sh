#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN="$ROOT/src/chronaura_fake"
TMP="$(mktemp -d)"
export CHRONAURA_ENGINE_LAB_LOCK="$TMP/engine-lab.lock"
trap 'rm -rf "$TMP"' EXIT
OUT="$TMP/direct.raw"
cat > "$TMP/direct.conf" <<EOF
path_mode = direct
capture_rate = 44100
capture_match = Sound Blaster, X-Fi
capture_dev = 1
playback_match = E30
playback_dev = 0
output_mode = pcm
direct_eq = ${DIRECT_EQ:-off}
direct_asrc = ${DIRECT_ASRC:-on}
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
EOF
export CHRONAURA_CARDS_FILE="$ROOT/tests/cards/porte_scambiate.txt" FAKE_OUT="$OUT"
export FAKE_RATE_MAX=192000 FAKE_PLAY_PPM="${FAKE_PLAY_PPM:-0}" FAKE_CAP_PPM="${FAKE_CAP_PPM:-0}"
set +e
"$BIN" --config "$TMP/direct.conf" >"$TMP/direct.log" 2>&1
rc=$?
set -e
cat "$TMP/direct.log"
[[ $rc -eq 78 ]] || { echo "FAIL Direct Engine: atteso blocco fail-closed (78), ottenuto $rc" >&2; exit 1; }
grep -q 'clock-domain relationship is unknown: fail-closed' "$TMP/direct.log" || { echo 'FAIL Direct Engine: rifiuto clock sconosciuto assente' >&2; exit 1; }
grep -q 'Direct ASRC is not implemented in the runtime' "$TMP/direct.log" || { echo 'FAIL Direct Engine: spiegazione ASRC non disponibile assente' >&2; exit 1; }
if [[ "${DIRECT_ASRC:-on}" == "on" || "${DIRECT_EQ:-off}" != "off" ]]; then
  grep -q 'direct_eq/direct_asrc configurati sono conservati ma ignorati' "$TMP/direct.log" || { echo 'FAIL Direct Engine: opzioni non supportate non segnalate' >&2; exit 1; }
fi
[[ ! -s "$OUT" ]] || { echo 'FAIL Direct Engine: output emesso senza prova attendibile di clock condiviso' >&2; exit 1; }
echo 'PASS Direct Engine fake ALSA: clock sconosciuto rifiutato; EQ/ASRC configurati non aggirano il guard'
