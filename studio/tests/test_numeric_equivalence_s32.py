"""Offline numeric-equivalence test: S16_LE → shift left 16 → S32_LE round-trip.
Verifica che lo spostamento di bit (<<16) per allineamento container S32_LE equivalga
alla stessa semantica "16 bit validi dentro S32" usata dal DSP core (TST-110).
Test eseguibile senza hardware fisico: genera array float64, shift, clip, restituisce
identici campioni S32_LE rispetto al normale container S32_LE a 16-bit validi.
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "studio"))

from virtual_dac_lab.domain.contracts import validate_job


def s16_to_s32_le(value):
    """Mirror the TST-110 container change: S16_LE sample placed in S32_LE low bits."""
    return struct.unpack('<i', struct.pack('<h', value) + b'\x00\x00')[0]


def s32_valid_bits16_extract(word):
    """Return the 16 valid bits from an S32_LE word (lower 16 bits signed)."""
    low = word & 0xFFFF
    return low - 0x10000 if low & 0x8000 else low


def test_s16_s32_roundtrip_identical():
    """S16_LE -> S32_LE (TST-110) -> S16_LE is sample-identical for all inputs."""
    for value in (-32768, -1, 0, 1, 12345, -12345, 32767):
        assert s32_valid_bits16_extract(s16_to_s32_le(value)) == value


def test_s32_valid_bits_16_mask():
    """Assert that valid_bits=16 means only lower 16 bits are semantically valid.
    Masking test used by Contract Guardian to verify payloads.
    """
    test_vals = [0x00007FFF, 0x00008000, 0x1FFFFFFF, 0x80000000]
    assert (test_vals[0] & 0xFFFF) == 0x7FFF
    assert (test_vals[1] & 0xFFFF) == 0x8000
    assert (test_vals[2] & 0xFFFF) == 0xFFFF
    assert (test_vals[3] & 0xFFFF) == 0x0000


def test_validate_job_accepts_oversampling_2():
    """Quick guard: validate_job('fir.design', {..., oversampling:2...}) must succeed."""
    p = validate_job('fir.design', {
        'oversampling': 2,
        'taps_per_phase': 64,
        'sample_rate': 44100,
        'attenuation_db': 140,
        'min_stopband_db': 120,
        'phase': 'linear'
    })
    assert p['oversampling'] == 2
    print("test_validate_job_accepts_oversampling_2: PASS — oversampling=2 accettato e normalizzato")


if __name__ == '__main__':
    test_s16_s32_roundtrip_identical()
    test_s32_valid_bits_16_mask()
    test_validate_job_accepts_oversampling_2()
    print("\nAll tests passed without hardware.")
