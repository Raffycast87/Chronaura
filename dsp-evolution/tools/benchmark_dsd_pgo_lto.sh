#!/usr/bin/env bash
# Paired, offline O3 vs PGO+LTO experiment for the DSD stream+modulator benchmark.
# Uses shortened but representative stimuli; does not touch the production binary.
set -Eeuo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$ROOT/experiments/bench_dsd_pipeline_rt.cpp"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
PROFILE="$TMP/profile"
mkdir -p "$PROFILE"
# Same exact binary path for collection/use; smaller loops make iteration fast.
sed -e 's/BLOCKS=1024/BLOCKS=128/' -e 's/trial<5/trial<3/' "$SRC" > "$TMP/bench_dsd_pipeline_pgo.cpp"
COMMON=(-O3 -std=c++17 -Wall -Wextra -pthread -march=x86-64 -mtune=haswell -msse4.2 -mno-avx -mno-avx2 -mno-fma)
BIN="$TMP/bench_dsd_pipeline"

echo '=== Baseline -O3 ==='
g++ "${COMMON[@]}" -I"$ROOT/src" -o "$BIN" "$TMP/bench_dsd_pipeline_pgo.cpp"
"$BIN" | tee "$TMP/baseline.log"
echo '=== PGO instrumentation build (not used for timing) ==='
g++ "${COMMON[@]}" -fprofile-generate="$PROFILE" -I"$ROOT/src" -o "$BIN" "$TMP/bench_dsd_pipeline_pgo.cpp"
"$BIN" > "$TMP/instrumented.log"
echo '=== PGO-use + LTO build ==='
g++ "${COMMON[@]}" -flto -fprofile-use="$PROFILE" -fprofile-correction -I"$ROOT/src" -o "$BIN" "$TMP/bench_dsd_pipeline_pgo.cpp" 2> "$TMP/compiler.log"
if grep -qi 'profile.*not found\|missing-profile' "$TMP/compiler.log"; then
  cat "$TMP/compiler.log" >&2
  echo 'FAIL: GCC did not find the collected PGO profile' >&2
  exit 2
fi
"$BIN" | tee "$TMP/pgo_lto.log"
sed -n 's/.*digest=\([0-9a-f]*\).*/\1/p' "$TMP/baseline.log" > "$TMP/digest.baseline"
sed -n 's/.*digest=\([0-9a-f]*\).*/\1/p' "$TMP/pgo_lto.log" > "$TMP/digest.pgo"
diff -u "$TMP/digest.baseline" "$TMP/digest.pgo"
python3 - "$TMP/baseline.log" "$TMP/pgo_lto.log" <<'PY'
import re,sys
pat=re.compile(r'rate=(\d+) profile=(\S+)\s+RT=([0-9.]+)x')
def rows(path):
    d={}
    for line in open(path):
        m=pat.search(line)
        if m: d[(int(m.group(1)),m.group(2))]=float(m.group(3))
    return d
b,p=map(rows,sys.argv[1:])
if b.keys()!=p.keys(): raise SystemExit('FAIL: benchmark matrix mismatch')
print('=== PGO+LTO paired delta vs -O3 (negative = faster) ===')
for k in sorted(b):
    delta=(p[k]/b[k]-1.0)*100.0
    print(f'{k[0]} Hz {k[1]:20s} O3={b[k]*100:6.2f}% PGO+LTO={p[k]*100:6.2f}% delta={delta:+6.1f}%')
print('PASS PGO/LTO experiment: GCC consumed the profile and all DSD pipeline digests match.')
PY
