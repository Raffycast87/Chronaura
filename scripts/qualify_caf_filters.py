#!/usr/bin/env python3
"""Reproducible CAF spectral audit using the same phase-major ordering as ca::Dsp.

This is an offline coefficient analysis, complementary to the C++ runtime impulse
regression. It does not claim CPU or physical DAC qualification.
"""
from __future__ import annotations
import argparse, json, math, struct
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DEFAULTS = [
    "x8_lin_1024.caf", "x8_min_1024.caf", "x8_lin_4096.caf",
    "x16_lin_2048.caf", "x16_min_2048.caf",
]


def inspect(path: Path) -> dict:
    raw = path.read_bytes()
    if len(raw) < 28 or raw[:4] != b"CAF1":
        raise ValueError(f"{path.name}: CAF header invalid")
    version, L, T, fs, phase, reserved = struct.unpack("<6I", raw[4:28])
    if version != 1 or reserved != 0 or len(raw) != 28 + L*T*8:
        raise ValueError(f"{path.name}: CAF geometry invalid")
    coeff = np.frombuffer(raw, dtype="<f8", offset=28).copy().reshape(L, T)
    if not np.isfinite(coeff).all():
        raise ValueError(f"{path.name}: non-finite coefficient")
    phase_sums = coeff.sum(axis=1)
    phase_l1 = np.abs(coeff).sum(axis=1)
    if np.max(np.abs(phase_sums - 1.0)) > 0.01:
        raise ValueError(f"{path.name}: phase DC sum outside loader tolerance")
    # ca::Dsp emits output frames in t-major order, with phases p inside each frame.
    impulse = coeff.T.reshape(-1)
    nfft = 1 << 20
    response = np.fft.rfft(impulse, n=nfft) / L
    freq = np.fft.rfftfreq(nfft, d=1.0/(fs*L))
    magnitude_db = 20.0*np.log10(np.maximum(np.abs(response), 1e-15))
    passband = magnitude_db[freq <= 20000.0]
    stopband = magnitude_db[freq >= 24100.0]
    energy = coeff * coeff
    sample_index = np.arange(T, dtype=np.float64)[None, :] * L + np.arange(L, dtype=np.float64)[:, None]
    energy_delay_out = float(np.sum(sample_index * energy) / np.sum(energy))
    ripple = float(passband.max() - passband.min())
    stop_peak = float(stopband.max())
    checks = {
        "finite_coefficients": True,
        "phase_dc_sums_within_0_01": bool(np.max(np.abs(phase_sums - 1.0)) <= 0.01),
        "passband_ripple_le_0_001_db": ripple <= 0.001,
        "stopband_peak_le_minus_140_db": stop_peak <= -140.0,
    }
    if T == 512:
        checks["long_filter_stopband_le_minus_150_db"] = stop_peak <= -150.0
    return {
        "file": path.name, "L": L, "T": T, "fs_in": fs, "fs_out": fs*L,
        "phase": "minimum" if phase else "linear",
        "passband_hz": [0, 20000], "stopband_from_hz": 24100,
        "passband_ripple_db": ripple, "stopband_peak_db": stop_peak,
        "phase_sum_min": float(phase_sums.min()), "phase_sum_max": float(phase_sums.max()),
        "max_phase_l1": float(phase_l1.max()), "global_l1": float(np.abs(impulse).sum()),
        "energy_centroid_delay_output_samples": energy_delay_out,
        "energy_centroid_delay_ms": 1000.0*energy_delay_out/(fs*L),
        "checks": checks, "pass": all(checks.values()),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", default="build/caf_spectral_qualification.json")
    ap.add_argument("filters", nargs="*", default=DEFAULTS)
    args = ap.parse_args()
    rows = [inspect(ROOT / "dsp-evolution" / "filters" / name) for name in args.filters]
    report = {"schema": "chronaura-caf-spectral-qualification/1", "method": "phase-major coefficient ordering reconstructed to runtime t-major output impulse", "nfft": 1 << 20, "filters": rows, "pass": all(x["pass"] for x in rows), "limitations": ["offline coefficient analysis only", "no real-time CPU/deadline qualification", "no physical DAC/audio qualification", "48 kHz CAF intentionally on standby"]}
    out = ROOT / args.output
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, allow_nan=False)+"\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report["pass"] else 1

if __name__ == "__main__":
    raise SystemExit(main())
