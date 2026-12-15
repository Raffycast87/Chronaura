#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; BIN="$ROOT/src/chronaura_fake"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
export CHRONAURA_ENGINE_LAB_LOCK="$TMP/engine-lab.lock"
cat > "$TMP/bad.conf" <<EOF
path_mode = direct
capture_rate = NaN
status_file =
EOF
set +e
"$BIN" --config "$TMP/bad.conf" >"$TMP/log" 2>&1
rc=$?
set -e
[[ $rc -eq 64 ]] || { cat "$TMP/log"; echo "FAIL NaN configuration accepted (exit $rc)" >&2; exit 1; }
grep -q 'configurazione rifiutata' "$TMP/log"
cat > "$TMP/dup.conf" <<EOF
path_mode = direct
capture_rate = 44100
capture_rate = 48000
EOF
set +e
"$BIN" --config "$TMP/dup.conf" >"$TMP/log2" 2>&1
rc=$?
set -e
[[ $rc -eq 1 ]] || { cat "$TMP/log2"; echo "FAIL duplicate key accepted (exit $rc)" >&2; exit 1; }
echo 'PASS strict configuration parser: NaN and duplicate keys rejected'
