#!/usr/bin/env python3
"""Analisi preliminare del dump DSD non impacchettato prodotto da tests/test_dsd.
Formato: un byte per bit, L/R interleaved; 0=-1, 1=+1. Richiede numpy e scipy.
La fondamentale nota viene rimossa con un fit least-squares; il residuo in banda
include rumore, armoniche e spurie (quindi la misura è conservativa).
"""
import argparse
import numpy as np
from scipy.signal import periodogram

p = argparse.ArgumentParser()
p.add_argument("dump", help="dump interleaved 0/1 prodotto da test_dsd")
p.add_argument("--rate", type=int, default=2_822_400)
p.add_argument("--tone", type=float, default=1000.0)
p.add_argument("--tone-r", type=float, default=431.0, help="frequenza del canale destro")
p.add_argument("--skip-ms", type=float, default=5.0)
p.add_argument("--tail", type=int, default=2000)
a = p.parse_args()
raw = np.fromfile(a.dump, dtype=np.uint8)
if raw.size == 0 or raw.size % 2 or np.any(raw > 1):
    raise SystemExit("dump non valido: attesi byte 0/1 interleaved L/R")
y = raw.reshape(-1, 2).astype(np.float64) * 2.0 - 1.0
start = int(a.skip_ms * 1e-3 * a.rate)
end = y.shape[0] - a.tail
if end - start < a.rate * 0.02:
    raise SystemExit("durata utile insufficiente per una misura spettrale")
t = np.arange(start, end, dtype=np.float64) / a.rate

def integrate(values, frequencies):
    return float(np.sum((values[:-1] + values[1:]) * 0.5 * np.diff(frequencies)))

for ch, name in enumerate(("L", "R")):
    tone_hz = a.tone if ch == 0 else a.tone_r
    segment = y[start:end, ch]
    design = np.column_stack((np.cos(2.0 * np.pi * tone_hz * t),
                              np.sin(2.0 * np.pi * tone_hz * t),
                              np.ones_like(t)))
    coeff, *_ = np.linalg.lstsq(design, segment, rcond=None)
    fitted = design @ coeff
    residual = segment - fitted
    f, psd = periodogram(residual, fs=a.rate, window="hann", detrend=False, scaling="density")
    band = (f >= 20.0) & (f <= 20_000.0)
    noise = integrate(psd[band], f[band])
    signal_amp = np.hypot(coeff[0], coeff[1])
    signal_power = signal_amp * signal_amp / 2.0
    snr = 10.0 * np.log10(max(signal_power, 1e-300) / max(noise, 1e-300))

    f0, psd0 = periodogram(segment, fs=a.rate, window="hann", detrend=False, scaling="density")
    ultra = f0 > 20_000.0
    ultra_power = integrate(psd0[ultra], f0[ultra])
    ultra_rel = 10.0 * np.log10(max(ultra_power, 1e-300) / max(signal_power, 1e-300))
    print(f"{name}: fondamentale {signal_amp:.6f} FS; residuo 20 Hz-20 kHz (rumore+distorsione) SNR = {snr:.1f} dB; "
          f"energia >20 kHz relativa alla fondamentale = {ultra_rel:+.1f} dB")
