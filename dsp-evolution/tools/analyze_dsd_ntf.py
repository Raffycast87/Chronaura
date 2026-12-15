#!/usr/bin/env python3
"""Analisi offline del dump prodotto da experiments/dsd_ntf_probe.cpp.

La misura reale integra il residuo 20 Hz-20 kHz escludendo la fondamentale
1 kHz; armoniche e spurie restano nel residuo (quindi e' una misura prudente,
piu' vicina a SINAD che a SNR puro). La stima teorica assume errore di
quantizzazione bianco, indipendente e varianza 1/3: non e' una prestazione
misurata del modulatore.
"""
import argparse
import math
import numpy as np


def theoretical_snr(fs, order, p, amplitude):
    wa = 2.0 * math.pi * 20000.0 / fs
    w = np.linspace(0.0, wa, 300001)
    numerator = 2.0 * np.sin(w / 2.0)
    denominator = np.sqrt((1.0 - p) ** 2 + 4.0 * p * np.sin(w / 2.0) ** 2)
    ntf = (numerator / denominator) ** order
    integrand = ntf * ntf
    integral = float(np.sum((integrand[1:] + integrand[:-1]) * np.diff(w) * 0.5))
    noise = (1.0 / 3.0) / math.pi * integral
    signal = amplitude * amplitude / 2.0
    return 10.0 * math.log10(signal / noise)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dump")
    ap.add_argument("--rate", type=int, required=True)
    ap.add_argument("--order", type=int, required=True)
    ap.add_argument("--amplitude", type=float, default=0.5)
    ap.add_argument("--duration", type=float, default=0.1)
    args = ap.parse_args()
    y8 = np.fromfile(args.dump, dtype=np.int8)
    expected = round(args.rate * args.duration)
    if len(y8) != expected:
        raise SystemExit(f"dump incompleto: {len(y8)} campioni, attesi {expected}")
    y = y8.astype(np.float64)
    n = len(y)
    Y = np.fft.rfft(y)
    power = (np.abs(Y) ** 2) / (n * n)
    if len(power) > 2:
        power[1:-1] *= 2.0
    f = np.fft.rfftfreq(n, 1.0 / args.rate)
    mask = (f >= 20.0) & (f <= 20000.0)
    tone_bin = round(1000.0 * n / args.rate)
    mask[tone_bin] = False
    residual = float(np.sum(power[mask]))
    signal = args.amplitude ** 2 / 2.0
    measured = 10.0 * math.log10(signal / residual) if residual > 0 else float("inf")
    p = 2.0 / (1.5 ** (1.0 / args.order)) - 1.0
    ideal = theoretical_snr(args.rate, args.order, p, args.amplitude)
    peak = (2.0 / (1.0 + p)) ** args.order
    print(f"measured_inband_residual_db={measured:.3f}")
    print(f"ideal_white_error_model_db={ideal:.3f}  (NOT measured)")
    print(f"NTF_Hinf={peak:.6f} p={p:.12f}")
    print(f"residual_power={residual:.12e} signal_power={signal:.12e}")
    # Top residual bins help identify tones/limit cycles.
    ids = np.flatnonzero(mask)
    if len(ids):
        top = ids[np.argsort(power[ids])[-8:][::-1]]
        print("largest_inband_residual_bins_hz_db:")
        for k in top:
            print(f"  {f[k]:9.1f} Hz  {10.0*math.log10(power[k]):9.2f} dB/bin")


if __name__ == "__main__":
    main()
