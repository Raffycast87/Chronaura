#!/usr/bin/env python3
"""Design a bounded *magnitude-only* E30 equalizer from a compatible public response curve.

This tool intentionally refuses to use a total-DAC response measured at another PCM rate.
It requires an explicit metadata JSON declaring the curve to be an analog-only magnitude
response, relevant to the 705.6-kHz chain, and provenance that can be audited.
It does not correct phase and cannot establish the response of the user's individual unit.
"""
from __future__ import annotations
import argparse, json
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.signal import firwin2, freqz, convolve

ROOT = Path(__file__).resolve().parents[1]
FS = 705_600


def design_compensation(response_csv: Path, metadata_path: Path, max_boost_db: float = 1.0,
                        num_taps: int = 16385, transition_start_hz: float = 18000.0,
                        transition_end_hz: float = 22050.0):
    meta = json.loads(metadata_path.read_text(encoding="utf-8"))
    scope = meta.get("response_scope")
    if scope != "analog_only_magnitude":
        raise ValueError("Refusing compensation: metadata response_scope must be 'analog_only_magnitude'. A full DAC curve at 192 kHz includes a sample-rate-dependent digital filter and is not interchangeable with the analog-only path at 705.6 kHz.")
    if meta.get("target_chain_sample_rate_hz") != FS:
        raise ValueError(f"Metadata target_chain_sample_rate_hz must be {FS}.")
    if not meta.get("source_url") or not meta.get("digitization_method") or not meta.get("curve_reviewed_by_human"):
        raise ValueError("Metadata must include source_url, digitization_method and curve_reviewed_by_human=true.")
    df = pd.read_csv(response_csv)
    if not {"frequency_hz", "gain_db"}.issubset(df.columns):
        raise ValueError("CSV requires frequency_hz,gain_db columns.")
    df = df[["frequency_hz", "gain_db"]].replace([np.inf, -np.inf], np.nan).dropna().sort_values("frequency_hz")
    df = df.groupby("frequency_hz", as_index=False).mean()
    f = df.frequency_hz.to_numpy(float); g = df.gain_db.to_numpy(float)
    if len(f) < 10 or f[0] < 0 or f[-1] < 20_000 or np.any(np.diff(f) <= 0):
        raise ValueError("Need >=10 unique points, strictly increasing, spanning 0..at least 20 kHz.")
    # Normalize the curve at 1 kHz to remove absolute gain, since DAC output voltages differ.
    g = g - np.interp(1000.0, f, g)
    # Bounded inverse: avoid creating excessive boosts/cuts from digitization noise.
    corr_db = np.clip(-g, -max_boost_db, max_boost_db)
    corr_db[f <= transition_start_hz] = np.clip(corr_db[f <= transition_start_hz], -max_boost_db, max_boost_db)
    # Fade correction to unity before the 44.1-kHz Nyquist region so it does not fight
    # the AURORA target's reconstruction/anti-imaging stopband.
    weights = np.ones_like(f)
    ramp = (f > transition_start_hz) & (f < transition_end_hz)
    weights[ramp] = (transition_end_hz - f[ramp]) / (transition_end_hz - transition_start_hz)
    weights[f >= transition_end_hz] = 0.0
    corr_db *= weights
    # Convert measured curve to a dense design grid; taper inverse to 0 dB by 22.05 kHz.
    f_design = np.unique(np.concatenate(([0.0], np.linspace(10.0, 20_000.0, 1600),
                                        [transition_start_hz, transition_end_hz, FS / 2])))
    cdb = np.interp(f_design, f, corr_db, left=corr_db[0], right=0.0)
    cdb[f_design >= transition_end_hz] = 0.0
    amp = 10 ** (cdb / 20.0)
    if num_taps % 2 == 0: num_taps += 1
    eq = firwin2(num_taps, f_design, amp, fs=FS, window=("kaiser", 8.6))
    # Unity DC gain ensures this filter only changes spectral shape, not nominal level.
    eq /= np.sum(eq)
    return eq, {"metadata": meta, "max_boost_db": max_boost_db, "num_taps": len(eq),
                "response_csv": str(response_csv), "sample_rate_hz": FS,
                "phase_correction": "none; magnitude-only linear-phase equalizer",
                "normalization": "gain normalized at 1 kHz; EQ DC sum normalized to 1",
                "frequency_region_corrected_hz": [0, transition_end_hz],
                "transition_taper_hz": [transition_start_hz, transition_end_hz],
                "limitation": "This compensates only the digitized analog-only magnitude curve; it does not infer the E30 phase or prove the user's unit response."}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("response_csv", type=Path, help="Reviewed public curve with frequency_hz,gain_db columns")
    ap.add_argument("--metadata", type=Path, required=True, help="Auditable metadata JSON for curve compatibility")
    ap.add_argument("--max-boost-db", type=float, default=1.0)
    ap.add_argument("--taps", type=int, default=16385)
    ap.add_argument("--out-dir", type=Path, default=ROOT / "data/e30/compensation_design")
    args = ap.parse_args()
    eq, report = design_compensation(args.response_csv, args.metadata, args.max_boost_db, args.taps)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"tap": np.arange(len(eq)), "coefficient_float64": eq}).to_csv(args.out_dir / "e30_magnitude_compensation.csv", index=False, float_format="%.17g")
    report["kernel_sum"] = float(np.sum(eq))
    report["peak_abs_coefficient"] = float(np.max(np.abs(eq)))
    (args.out_dir / "compensation_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))

if __name__ == "__main__": main()
