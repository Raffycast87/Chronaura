#!/usr/bin/env python3
"""Offline exact-model peak measurements for the 2x CAF filters (catalog fill).

Replicates dsp-evolution/tools/build_catalog.py::peaks_for (same test signals,
same output window y[4096:-20000], same -12 dB measurement gain reported back
to 0 dB) but runs on the exact float64 polyphase model instead of the
tests/test_dsp binary. That model is the one validated against the real
engine in signal_battery 'golden' (error <= 0.5 LSB32 at 32-bit output), so
these are measurements, not estimates. The Amir EQ preset coefficients are
the RBJ formulas already mirrored in scripts/qualify_eq_fir_headroom.py and
dsp-evolution/src/dsp.hpp (HP30/0.707, +1.5 dB@65 Q0.8, +2.5 dB@2800 Q1.2,
-0.8 dB shelf@12000 S1.0), applied at fs_in before the FIR exactly as the
engine does. NOTE: the engine's eq_auto=0 path applies no extra compensation
gain here; peak values are therefore 'effective' at 0 dB reference, matching
build_catalog's convention (gain removed analytically)."""
import json, math, struct
from pathlib import Path
import numpy as np
from scipy import signal as sg

ROOT = Path(__file__).resolve().parents[2]
FILT = ROOT / 'dsp-evolution' / 'filters'
GAIN = -12.0
FS = 44100


def read_caf(path):
    b = Path(path).read_bytes()
    assert b[:4] == b'CAF1'
    v, L, T, fs, ph, _ = struct.unpack('<6I', b[4:28])
    return np.frombuffer(b[28:], dtype='<f8').reshape(L, T), L, T


def _hp(f, q, fs):
    w = 2 * math.pi * f / fs; c = math.cos(w); al = math.sin(w) / (2 * q); a0 = 1 + al
    return ((1 + c) / 2 / a0, -(1 + c) / a0, (1 + c) / 2 / a0, -2 * c / a0, (1 - al) / a0)


def _peak(f, gdb, q, fs):
    A = 10 ** (gdb / 40); w = 2 * math.pi * f / fs; al = math.sin(w) / (2 * q); c = math.cos(w); a0 = 1 + al / A
    return ((1 + al * A) / a0, -2 * c / a0, (1 - al * A) / a0, -2 * c / a0, (1 - al / A) / a0)


def _shelf(f, gdb, s, fs):
    A = 10 ** (gdb / 40); w = 2 * math.pi * f / fs; sw = math.sin(w); cw = math.cos(w)
    al = sw / 2 * math.sqrt((A + 1 / A) * (1 / s - 1) + 2); sq = 2 * math.sqrt(A) * al; a0 = (A + 1) + (A - 1) * cw + sq
    return (A * ((A + 1) - (A - 1) * cw + sq) / a0, 2 * A * ((A - 1) - (A + 1) * cw) / a0,
            A * ((A + 1) - (A - 1) * cw - sq) / a0, -2 * ((A - 1) + (A + 1) * cw) / a0,
            ((A + 1) + (A - 1) * cw - sq) / a0)


def _apply_eq(x, eq):
    if eq == 'off':
        return x
    y = x
    for (b0, b1, b2, a1, a2) in (_hp(30.0, 0.707, FS), _peak(65.0, 1.5, 0.8, FS),
                                _peak(2800.0, 2.5, 1.2, FS), _shelf(12000.0, -0.8, 1.0, FS)):
        y = sg.lfilter([b0, b1, b2], [1.0, a1, a2], y)
    return y


def _engine_model(x16, P, L, eq):
    """Exact float64 equivalent of sb.engine(..., bits=32, eq_auto=0) at gain GAIN.
    x16: int16 mono test signal. Returns float64 at fs_out*L (gain included)."""
    x = _apply_eq(x16.astype(np.float64) / 32768.0, eq) * 10 ** (GAIN / 20.0)
    y = np.zeros(len(x) * L)
    for p in range(L):
        y[p::L] = sg.fftconvolve(x, P[p])[:len(x)]
    return y


def peaks_for(path, eq):
    P, L, T = read_caf(path)
    sq = []
    for per in list(range(4, 25)) + [32, 48, 64]:
        t = np.arange(FS); x = np.where((t % per) < per / 2.0, 32767, -32767).astype(np.int16)
        y = _engine_model(x, P, L, eq)
        sq.append(20 * np.log10(np.abs(y[4096:-20000]).max()) - GAIN)
    b_, a_ = sg.butter(2, 0.5); nz = {}
    for drive in (2, 4, 16):
        z = sg.lfilter(b_, a_, np.random.default_rng(5).normal(size=FS * 3))
        x = np.round(np.clip(drive * z / z.std() / 3, -1, 1) * 32767).astype(np.int16)
        y = _engine_model(x, P, L, eq)
        nz[drive] = 20 * np.log10(np.abs(y[4096:-20000]).max()) - GAIN
    loud = max(max(sq), nz[2], nz[4])
    return dict(square_worst_db=round(float(max(sq)), 2), noise_drive2_db=round(float(nz[2]), 2),
                noise_drive4_db=round(float(nz[4]), 2), loud_masters_db=round(float(loud), 2),
                extreme_db=round(float(nz[16]), 2),
                recommended_effective_gain_db=-float(np.ceil((loud + 0.5) / 0.5) * 0.5))


if __name__ == '__main__':
    out = {}
    for name in ('x2_lin_1024.caf', 'x2_min_1024.caf'):
        out[name] = {eq: peaks_for(FILT / name, eq) for eq in ('off', 'amir')}
        print(name, json.dumps(out[name]))
    print('MEASURED_OK')
