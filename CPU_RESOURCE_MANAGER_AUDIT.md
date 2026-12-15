# CPU Resource Manager — audit and development plan

## Current implementation (confirmed in source)
- `dsp-evolution/src/cpu_scheduler.hpp` already detects allowed CPU topology and physical-core representatives on POSIX/Linux and Windows.
- It creates a three-role placement plan: capture, DSP (currently the combined audio processing/playback loop), and control.
- Linux thread affinity is applied/read back per thread; realtime scheduling uses `SCHED_FIFO` when requested and reports observed/effective status. Windows path uses affinity/MMCSS.
- Automatic profiles are conservative for 1 core, share the capture/DSP pipeline on 2 physical cores, and separate service/control, capture and DSP on >=3 physical cores where topology is verified.
- Manual configuration exists through `cpu_capture`, `cpu_dsp`, `cpu_control` (auto or CPU index; `-1` means no affinity requested).
- Engine telemetry exposes scheduler placement; Studio displays placement/state and warns that affinity is not equivalent to IRQ/cgroup/kernel isolation.
- Existing offline policy test: `dsp-evolution/tests/test_cpu_scheduler.cpp` covers six policy/parser cases. `make cpu-scheduler-test` was run during this audit and PASS.

## Scope boundary
Affinity currently attaches to existing Engine threads/roles, not every conceptual module. Playback is part of the DSP/output loop, and Studio/API, telemetry, AudioLab, IRQs and kernel workers are not individually pinned by this Engine scheduler. No kernel isolation or IRQ-affinity changes are made.

## Development sequence
1. VM42 baseline discovery: CPU topology, allowed CPU set, SMT/core mapping, kernel policy, IRQ layout and existing services, without changing system settings.
2. Contracts/config: clarify named workload roles, config schema, capability-aware validation, UI/API status and persistence; maintain backwards compatibility for existing three CPU keys.
3. Expand role mapping only where distinct threads exist and where thread ownership is clear (do not split or add synchronization in realtime path solely to pin work).
4. Profile strategy: auto (safe default), manual, and optional measured profiles; never claim isolation if only affinity was applied.
5. Observability: report requested, applied, verified affinity/policy, CPU utilization and relevant audio metrics, with unsupported states explicit.
6. VM42 test matrix: compare default vs affinity/profile changes, one/two/multi-core, SMT where available, load/no-load, long-duration, XRUN, latency and stability. Avoid subjective sonic claims absent evidence.
7. Release gate: no defaults changed until native hardware evidence and regressions pass; preserve safe fallback and reversible configuration.

## Current gaps / questions to answer on VM42
- Confirm thread-role topology against actual engine thread structure and runtime snapshot.
- Validate automatic core selection against real VM42 topology and Volumio/kernel allowed CPU set.
- Decide whether a separate playback role is technically warranted; currently capture and DSP/output separation is constrained by existing thread architecture.
- Determine telemetry feasibility for per-thread CPU usage without burdening realtime threads.
- UI/API affordance for workload-role profiles, constraints and safe fallback.
- Explicit tests for affinity requests outside allowed CPUs, hot config behavior and read-back/reporting consistency.
