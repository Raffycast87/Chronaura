#!/usr/bin/env python3
"""Analyze signed-byte (+1/-1) DSD experimental bitstream over 20 Hz..20 kHz."""
import argparse
import numpy as np

p = argparse.ArgumentParser()
p.add_argument('raw')
p.add_argument('--rate', type=int, required=True)
p.add_argument('--amplitude', type=float, required=True)
p.add_argument('--frequency', type=float, default=1000.0)
a = p.parse_args()
y = np.fromfile(a.raw, dtype=np.int8).astype(np.float64)
if len(y) < 4096:
    raise SystemExit('bitstream troppo corto')
# Exact coherent rectangular FFT: user must ensure integer number of sine cycles.
x = a.amplitude * np.sin(2*np.pi*a.frequency*np.arange(len(y))/a.rate)
Y = np.fft.rfft(y)
X = np.fft.rfft(x)
f = np.fft.rfftfreq(len(y), 1.0/a.rate)
# Power normalization cancels in ratio. Fundamental bin is excluded from residual.
fund = int(round(a.frequency * len(y) / a.rate))
band = (f >= 20.0) & (f <= 20000.0)
residual = band.copy()
residual[fund] = False
signal_power = np.abs(Y[fund])**2
noise_power = np.sum(np.abs(Y[residual])**2)
# Also report fundamental amplitude and in-band residual relative to full-scale sine power.
snr = 10*np.log10(signal_power / max(noise_power, np.finfo(float).tiny))
# Compare output fundamental against requested input fundamental.
input_fund = np.abs(X[fund])
fund_gain_db = 20*np.log10(max(np.abs(Y[fund]), 1e-300)/max(input_fund,1e-300))
residual_dbfs = 10*np.log10(max(noise_power,1e-300)/(len(y)**2/4.0))
print(f'samples={len(y)} duration={len(y)/a.rate:.9f}s bin_spacing={a.rate/len(y):.3f}Hz')
print(f'fundamental_bin={fund} freq={f[fund]:.6f}Hz gain_error={fund_gain_db:+.6f}dB')
print(f'inband_residual={residual_dbfs:.3f}dBFS SNR_vs_fundamental={snr:.3f}dB')
print('NOTE: this is a single-tone residual metric, not a certified wideband SNR or proof of 180 dB.')
