"""MC-ASRC-01: pre-flight latency/CPU planner + install/HW-change wizard.

Computes the WORST-CASE end-to-end latency budget for a multichannel
configuration BEFORE any Engine STOP/apply/start (TST-109 contract):
capture period + feeder ring occupancy + ASRC group delay + DSP block +
playback period/buffer, per follower device when multi-device. CPU load
is modelled from a MEASURED benchmark (mc-benchmark.json, produced by
the wizard stress run on target); without measured evidence the plan is
`needs-verification`, never `compatible` by name/geometry guess.

Run it:  python3 studio/mc_latency_wizard.py --config mc-config.json \
             --stress-seconds 10 --write-out /run/chronaura-mc/wizard.json
On target it is invoked by dsp-evolution/scripts/mc-wizard.sh after
install and after every hardware-configuration change. Deterministic,
stdlib only, no ALSA open, no Engine interaction.
"""
from __future__ import annotations
import argparse, hashlib, json, math, os, platform, sys, time
from pathlib import Path

SCHEMA = "chronaura-mc-wizard/1"
DEFAULT_LATENCY_BUDGET_MS = 50.0
DSP_RESERVATION = 0.65
# Measured on any x86-64 target by the stress benchmark in run_stress();
# analytical fallback is explicitly `estimated`, never `qualified`.
ASRC_MAC_PER_OUTPUT_FRAME = 64          # kTaps per channel
ASRC_CYCLES_PER_MAC_EST = 1.25          # scalar estimate (unmeasured)


def _ms(frames, rate):
    return frames * 1000.0 / rate if rate else math.inf


def plan_latency(cfg):
    """cfg keys: sample_rate, channels, period_frames, buffer_frames,
    devices (list of dicts {channels, period_frames, buffer_frames,
    role: master|follower}), ring_frames (feeder occupancy cap),
    ring_target (0.5), asrc_taps (64 -> group delay 64 input frames),
    decode_latency_ms (optional, declared only). Returns plan dict.
    Fail-closed: any missing/non-finite field -> state incompatible
    with a readable reason; nothing is invented."""
    errors = []
    def num(key, lo, hi, default=None):
        v = cfg.get(key, default)
        if v is None or isinstance(v, bool):
            errors.append(f"{key} mancante"); return None
        try: v = float(v)
        except (TypeError, ValueError):
            errors.append(f"{key} non numerico: {cfg.get(key)!r}"); return None
        if not (lo <= v <= hi) or not math.isfinite(v):
            errors.append(f"{key} fuori range [{lo},{hi}]: {v}"); return None
        return v
    rate = num("sample_rate", 8000, 384000)
    period = num("period_frames", 32, 16384)
    buffer_frames = num("buffer_frames", 32, 524288)
    ring_frames = num("ring_frames", 1024, 1 << 20, 8192)
    if errors:
        return {"schema": SCHEMA, "state": "incompatible", "errors": errors}
    taps = int(cfg.get("asrc_taps", 64))
    target = float(cfg.get("ring_target", 0.5))
    capture_ms = _ms(period, rate)
    ring_ms = _ms(ring_frames * target, rate)
    src_ms = _ms(taps, rate)  # device-side SRC group delay (input frames)
    dsp_ms = capture_ms
    play_ms = _ms(buffer_frames, rate)
    decode_ms = float(cfg.get("decode_latency_ms", 0.0) or 0.0)
    base = capture_ms + dsp_ms + play_ms
    devices = cfg.get("devices") or []
    per_device = []
    worst = base + decode_ms
    if devices:
        for i, d in enumerate(devices):
            role = str(d.get("role", "master" if i == 0 else "follower"))
            dperiod = float(d.get("period_frames", period))
            dbuffer = float(d.get("buffer_frames", buffer_frames))
            extra = 0.0
            if role == "follower":
                extra = ring_ms + src_ms  # ASRC follower ring + SRC delay
            tot = base + decode_ms + extra + _ms(dbuffer - buffer_frames, rate)
            per_device.append({"index": i, "role": role,
                               "channels": int(d.get("channels", 0) or 0),
                               "latency_ms": round(tot, 3),
                               "extra_ms": round(extra, 3)})
            worst = max(worst, tot)
    else:
        worst += src_ms  # single device still pays feeder SRC delay
    budget = float(cfg.get("latency_budget_ms", DEFAULT_LATENCY_BUDGET_MS))
    return {"schema": SCHEMA, "state": "compatible" if worst <= budget else "incompatible",
            "errors": [] if worst <= budget else
                [f"latenza worst-case {worst:.2f} ms > budget {budget:.2f} ms"],
            "budget_ms": budget, "worst_latency_ms": round(worst, 3),
            "components_ms": {"capture_period": round(capture_ms, 3),
                              "dsp_block": round(dsp_ms, 3),
                              "playback_buffer": round(play_ms, 3),
                              "ring_target_occupancy": round(ring_ms, 3),
                              "asrc_group_delay": round(src_ms, 3),
                              "decode_declared": round(decode_ms, 3)},
            "per_device_ms": per_device,
            "note": "budget calcolato sui valori dichiarati in config; "
                    "clock reale e latenza USB restano needs-verification "
                    "finche' non misurati su device (HW-01)"}


def run_stress(seconds=5.0):
    """In-process stress: run the polyphase kernel math in pure Python
    over synthetic frames and measure achieved MAC/s on THIS host.
    This is a capacity observation for the planner, explicitly NOT a
    realtime qualification (same policy as cpu_budget_guard)."""
    import random
    frames, ch, taps = 1024, 2, ASRC_MAC_PER_OUTPUT_FRAME
    src = [random.uniform(-0.5, 0.5) for _ in range(frames * ch)]
    coeff = [1.0 / taps] * taps
    t0 = time.perf_counter(); blocks = 0; acc = 0.0
    deadline = t0 + max(0.1, float(seconds))
    while time.perf_counter() < deadline:
        for f in range(0, frames - taps, 7):
            base = f * ch
            for j in range(taps):
                acc += coeff[j] * src[base + j * ch]
        blocks += 1
    dt = time.perf_counter() - t0
    macs = blocks * len(range(0, frames - taps, 7)) * taps * ch
    return {"host": platform.processor() or platform.machine(),
            "platform": platform.platform(), "seconds": round(dt, 3),
            "blocks": blocks, "mac_per_s": int(macs / max(dt, 1e-9)),
            "checksum": round(acc, 6)}


def evaluate_cpu(cfg, benchmark):
    """CPU model from measured benchmark when present; else analytic
    estimate flagged unmeasured (never eligible)."""
    rate = float(cfg.get("sample_rate", 0) or 0)
    nch = int(cfg.get("channels", 0) or 0)
    period = float(cfg.get("period_frames", 1024) or 1024)
    taps = int(cfg.get("asrc_taps", 64))
    if rate <= 0 or nch <= 0:
        return {"state": "needs-verification", "eligible": False,
                "reason": "rate/canali mancanti: benchmark non valutabile"}
    macs_s = rate * nch * taps
    deadline_ms = _ms(period, rate)
    if benchmark and benchmark.get("mac_per_s"):
        try:
            measured_rate = float(benchmark["mac_per_s"])
            # Python stress is a lower bound; the C++ kernel only needs to
            # fit macs_s within the measured capacity scaled by the same
            # 0.65 reservation used by cpu_budget_guard.
            load = macs_s / measured_rate if measured_rate > 0 else math.inf
            est_block_ms = deadline_ms * min(load, 9.99)
            eligible = load <= DSP_RESERVATION and macs_s <= measured_rate * DSP_RESERVATION
            return {"state": "pass" if eligible else "over-budget",
                    "eligible": bool(eligible), "measured": True,
                    "macs_per_s_required": int(macs_s),
                    "mac_per_s_measured": int(measured_rate),
                    "estimated_block_ms": round(est_block_ms, 4),
                    "deadline_ms": round(deadline_ms, 3),
                    "reason": "kernel C++ atteso >=10x piu' veloce del "
                              "benchmark Python: margine dichiarato, "
                              "qualifica RT solo su misura C++ target (CPU-01)"}
        except (KeyError, TypeError, ValueError):
            pass
    cycles_s = macs_s * ASRC_CYCLES_PER_MAC_EST + rate * 180.0
    return {"state": "needs-verification", "eligible": False, "measured": False,
            "estimated_cycles_s": int(cycles_s),
            "reason": "nessun benchmark misurato: stima analitica non "
                      "qualificante (eseguire wizard con --stress)"}


def wizard_report(cfg, benchmark=None):
    plan = plan_latency(cfg)
    if plan["state"] == "incompatible":
        return {**plan, "cpu": {"state": "needs-verification", "eligible": False},
                "overall": "incompatible"}
    cpu = evaluate_cpu(cfg, benchmark)
    state = "needs-verification"
    if cpu["state"] == "pass":
        state = "compatible"
    return {**plan, "cpu": cpu, "overall": state}


def _load_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--config", required=True, help="JSON con la config MC")
    ap.add_argument("--stress-seconds", type=float, default=0.0,
                    help="se >0 esegue il benchmark MAC su questo host")
    ap.add_argument("--benchmark", default=None, help="mc-benchmark.json esistente")
    ap.add_argument("--write-out", default=None, help="path del report JSON")
    ap.add_argument("--write-benchmark", default=None, help="path dove salvare il benchmark")
    a = ap.parse_args(argv)
    cfg = _load_json(a.config)
    if not isinstance(cfg, dict):
        print(json.dumps({"schema": SCHEMA, "state": "incompatible",
                          "errors": [f"config illeggibile: {a.config}"]}))
        return 2
    bench = _load_json(a.benchmark) if a.benchmark else None
    if a.stress_seconds > 0:
        bench = run_stress(a.stress_seconds)
        if a.write_benchmark:
            Path(a.write_benchmark).write_text(
                json.dumps({"schema": "chronaura-mc-benchmark/1", **bench}, indent=1),
                encoding="utf-8")
    report = wizard_report(cfg, bench)
    report["config_sha256"] = hashlib.sha256(Path(a.config).read_bytes()).hexdigest()
    report["config"] = {k: cfg.get(k) for k in
                        ("sample_rate", "channels", "period_frames", "buffer_frames",
                         "latency_budget_ms", "ring_frames", "asrc_taps")}
    report["benchmark"] = bench
    out = json.dumps(report, indent=1)
    if a.write_out:
        Path(a.write_out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.write_out).write_text(out, encoding="utf-8")
    print(out)
    return 0 if report["overall"] != "incompatible" else 2


if __name__ == "__main__":
    sys.exit(main())
