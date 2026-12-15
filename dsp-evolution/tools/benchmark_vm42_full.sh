#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
echo "=== ChronAura VM42 CPU calibration ==="
grep -m1 'model name' /proc/cpuinfo || true
lscpu | grep -E 'Architecture:|CPU\(s\):|Model name:|MHz:|CPU max MHz:|CPU min MHz:' | head -8 || true
echo "=== ISA policy / binary ==="
make -C src vm42-isa-test
make -C src direct-path-bench
make -C src biquad-sse2-bench
make -C src bench-caf-sse2
make -C src dsd-block-bench DSD_BENCH_BLOCKS=64
make -C src dsd-pipeline-bench
if command -v perf >/dev/null 2>&1; then
  echo "=== Hardware counters: Direct Path ==="
  perf stat -r 3 -e cycles,instructions,branches,branch-misses,cache-misses experiments/bench_direct_path || echo "perf counters unavailable; CPU-time ratios above remain valid."
  echo "=== Hardware counters: DSD256 stereo block ==="
  perf stat -r 3 -e cycles,instructions,branches,branch-misses,cache-misses experiments/bench_dsd_block 4096 64 || echo "perf counters unavailable; CPU-time ratios above remain valid."
  echo "=== DSD256 stream + DoP256 ==="
  perf stat -r 3 -e cycles,instructions,branches,branch-misses,cache-misses experiments/bench_dsd_pipeline_rt || echo "perf counters unavailable; CPU-time ratios above remain valid."
else
  echo "perf unavailable. Benchmark reports process CPU time and one-core real-time share."
fi
