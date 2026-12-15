#!/usr/bin/env python3
"""Audit the public evidence and high-rate passband implications for the original Topping E30.

This computes only quantities supported by published AK4493 filter specifications.
It does NOT claim to model the E30's unit-specific analog output or its full complex transfer.
"""
from __future__ import annotations
import csv, json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FS_OUT = 705_600
FS_CD = 44_100
FS_QUAD = 192_000

# Public AK4493 filter anchors, as described in the retrieved datasheet material.
# The filter edge scales with fs; these calculations are extrapolations of normalized
# digital-filter passband edges, not analog-output measurements of an E30 at 705.6 kHz.
profiles = [
    {
        "e30_setting": "F-3 Short Delay Sharp Roll-Off (default per manual)",
        "source_anchor_fs_hz": FS_CD,
        "source_passband_edge_hz": 20_000.0,
        "passband_tolerance_db": 0.01,
        "source": "AK4493 datasheet short-delay sharp roll-off characteristics at 44.1 kHz",
        "calculation": "edge_at_705k6 = edge_at_44k1 * 705600/44100",
        "evidence_class": "datasheet-derived digital-filter extrapolation",
    },
    {
        "e30_setting": "F-2 Slow Roll-Off (conservative slower filter example)",
        "source_anchor_fs_hz": FS_QUAD,
        "source_passband_edge_hz": 35_200.0,
        "passband_tolerance_db": 0.01,
        "source": "AK4493 datasheet slow roll-off characteristics at 192 kHz",
        "calculation": "edge_at_705k6 = edge_at_192k * 705600/192000",
        "evidence_class": "datasheet-derived digital-filter extrapolation",
    },
]
rows = []
for p in profiles:
    edge = p["source_passband_edge_hz"] * FS_OUT / p["source_anchor_fs_hz"]
    rows.append({
        **p,
        "output_sample_rate_hz": FS_OUT,
        "estimated_passband_edge_at_705k6_hz": edge,
        "20khz_as_fraction_of_edge": 20_000.0 / edge,
        "in_audio_band_to_20khz": "inside stated/scaled digital passband",
        "warning": "Does not characterize the E30 analog stage, unit variation, phase, or full complex output transfer.",
    })

(ROOT / "data/e30/e30_highrate_passband_audit.json").write_text(
    json.dumps({
        "title": "Topping E30 original / AK4493 high-rate passband audit",
        "output_rate_hz": FS_OUT,
        "source_rate_hz": FS_CD,
        "conclusion": "The documented AK4493 PCM digital-filter passbands scale with sample rate. At 705.6 kHz their transition regions are far above 20 kHz; therefore do not apply an inverse based blindly on a total-output response measured at 192 kHz.",
        "rows": rows,
        "not_known": [
            "The individual unit's complex output transfer H_E30(f) at 705.6 kHz.",
            "A complete phase response for the analog output path.",
            "A public, calibrated analog-only magnitude curve suitable for numerical inverse compensation.",
            "Exact AK4493 factory coefficient arrays for each E30 PCM filter setting.",
        ],
    }, indent=2, ensure_ascii=False), encoding="utf-8")

with (ROOT / "data/e30/e30_highrate_passband_audit.csv").open("w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
    w.writeheader(); w.writerows(rows)
print(json.dumps({"output_rate_hz": FS_OUT, "rows": rows}, indent=2))
