#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN="$ROOT/experiments/dsd_lookahead_lab"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

g++ -O3 -std=c++17 -Wall -Wextra -o "$BIN" "$ROOT/experiments/dsd_lookahead_lab.cpp"
BASE="$($BIN 2822400 5 1.5 0.5 0.02 1 1 "$TMP/base.raw")"
TREE="$($BIN 2822400 5 1.5 0.5 0.02 32 8 "$TMP/tree.raw")"
BASE_METRIC="$(python3 "$ROOT/tools/analyze_dsd_lookahead.py" "$TMP/base.raw" --rate 2822400 --amplitude 0.5)"
TREE_METRIC="$(python3 "$ROOT/tools/analyze_dsd_lookahead.py" "$TMP/tree.raw" --rate 2822400 --amplitude 0.5)"
printf '%s\n%s\n%s\n%s\n' "$BASE" "$TREE" "$BASE_METRIC" "$TREE_METRIC"
python3 - "$BASE_METRIC" "$TREE_METRIC" <<'PY'
import re, sys

def get(s):
    m = re.search(r'SNR_vs_fundamental=([-+0-9.]+)dB', s)
    if not m: raise SystemExit('metrica SNR non trovata')
    return float(m.group(1))
b, t = map(get, sys.argv[1:])
if t < b + 3.0:
    raise SystemExit(f'FAIL: look-ahead improvement {t-b:.2f} dB < 3 dB')
print(f'PASS: look-ahead improvement {t-b:.2f} dB')
PY
# The aggressive Hinf=2 candidate is deliberately a stability-boundary test.
if "$BIN" 2822400 5 2.0 0.5 0.02 32 8 >"$TMP/unstable.log" 2>&1; then
  echo "FAIL: Hinf=2 unexpectedly passed the short stability-boundary test" >&2
  exit 1
fi
grep -q 'DIVERGENZA' "$TMP/unstable.log"
echo "PASS: aggressive Hinf=2 candidate correctly rejected by divergence guard"
