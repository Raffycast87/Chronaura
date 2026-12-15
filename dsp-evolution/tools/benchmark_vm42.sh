#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
make -C src biquad-sse2-bench
BIN="$ROOT/experiments/bench_biquad_sse2"
echo "=== CPU info ==="
grep -m1 'model name' /proc/cpuinfo || true
lscpu | grep -E 'Architecture:|CPU\(s\):|Model name:|Flags:' | head -4 || true
echo "=== wall-time benchmark ==="
"$BIN" both
if command -v perf >/dev/null 2>&1; then
  echo "=== perf stat scalar ==="
  if ! perf stat -r 3 -e cycles,instructions,branches,branch-misses,cache-misses "$BIN" --scalar; then
    echo "perf non autorizzato dal kernel: wall-time disponibile, CPI/N/D." >&2
  fi
  echo "=== perf stat SSE2 ==="
  if ! perf stat -r 3 -e cycles,instructions,branches,branch-misses,cache-misses "$BIN" --sse2; then
    echo "perf non autorizzato dal kernel: wall-time disponibile, CPI/N/D." >&2
  fi
else
  echo "perf non installato: benchmark temporale completato; per CPI installare il pacchetto perf del kernel."
fi
