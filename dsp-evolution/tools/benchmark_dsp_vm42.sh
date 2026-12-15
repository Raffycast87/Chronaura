#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
echo "=== ChronAura VM42 DSP benchmark ==="
echo "Target ISA: x86-64 / SSE2 / SSE4.1 / SSE4.2; AVX, AVX2, FMA disabilitati"
make -C src vm42-isa-test
make -C src biquad-sse2-bench
make -C src bench-caf-sse2
make -C src dsd-block-bench DSD_BENCH_BLOCKS=64
echo "=== Full binary check (se chronaura_fake e' presente) ==="
if [[ -x src/chronaura_fake ]]; then
  CHRONAURA_CHECK_BINARY=src/chronaura_fake bash tools/check_vm42_isa.sh
fi
echo "=== Perf counters ==="
if command -v perf >/dev/null 2>&1; then
  echo "Per contatori dettagliati: perf stat -r 5 -e cycles,instructions,branches,branch-misses,cache-misses ./experiments/bench_dsd_block 4096 64"
  echo "Se perf_event_paranoid o il kernel negano l'accesso, usare i tempi CPU riportati dal benchmark."
else
  echo "perf non disponibile: CPI e contatori hardware non misurabili in questa sessione."
fi
