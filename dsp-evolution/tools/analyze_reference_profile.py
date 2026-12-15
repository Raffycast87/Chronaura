#!/usr/bin/env python3
"""Analisi coerente di un tono DSD256 raw (+1/-1 per bit).

Misura il rapporto fra potenza della fondamentale effettivamente ricostruita
ed energia residua 20 Hz-20 kHz, escludendo soltanto il bin della fondamentale.
Armoniche, spurie e rumore in banda restano nel residuo. Non e' una misura
multitone, music-wide SNR, THD+N analogica o prestazione di un DAC.
"""
import argparse
import math
import numpy as np

p = argparse.ArgumentParser()
p.add_argument("dump")
p.add_argument("--rate", type=int, default=11289600)
p.add_argument("--amplitude", type=float, required=True, help="ampiezza nominale del tono in ingresso")
p.add_argument("--frequency", type=float, default=1000.0)
a = p.parse_args()
y = np.fromfile(a.dump, dtype=np.int8).astype(np.float64)
if not len(y):
    raise SystemExit("dump vuoto")
Y = np.fft.rfft(y)
power = (np.abs(Y) ** 2) / (len(y) ** 2)
if len(power) > 2:
    power[1:-1] *= 2.0
freq = np.fft.rfftfreq(len(y), 1.0 / a.rate)
mask = (freq >= 20.0) & (freq <= 20000.0)
bin0 = round(a.frequency * len(y) / a.rate)
if bin0 >= len(power) or abs(freq[bin0] - a.frequency) > (a.rate / len(y) * 1e-7):
    raise SystemExit("tono non coerente con la lunghezza del dump")
measured_amp = math.sqrt(max(0.0, 2.0 * float(power[bin0])))
mask[bin0] = False
residual = float(power[mask].sum())
signal = measured_amp ** 2 / 2.0
meas = 10.0 * math.log10(signal / residual) if residual > 0 else float("inf")
ids = np.flatnonzero(mask)
top = ids[np.argsort(power[ids])[-8:][::-1]] if len(ids) else []
print(f"samples={len(y)} duration={len(y)/a.rate:.6f}s tone_bin={bin0} tone_hz={freq[bin0]:.6f}")
print(f"fundamental_amplitude_measured={measured_amp:.9f} nominal={a.amplitude:.9f}")
print(f"inband_residual_ratio_db={meas:.3f}")
print("largest_residual_bins_hz_dB/bin:")
for k in top:
    print(f"{freq[k]:10.2f} {10*math.log10(power[k]):9.2f}")
