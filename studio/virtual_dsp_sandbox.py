"""Offline-only DSP qualification models for the ChronAura virtual Sandbox.

This module never opens audio devices and is not imported by the real-time Engine.
NR uses an explicitly supplied noise-only reference; it is experimental and
must not be promoted to runtime without separate CPU/latency qualification.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal
import numpy as np
from scipy.special import exp1

NRMode = Literal["off", "mmse_log"]
DitherMode = Literal["off", "tpdf", "hp_tpdf"]
NoiseShape = Literal["off", "ns1", "ns2"]


@dataclass(frozen=True)
class NRReport:
    algorithm: str
    fft_size: int
    hop_size: int
    overlap_percent: int
    estimated_latency_ms: float
    input_rms: float
    output_rms: float
    gain_min: float
    gain_mean: float
    transient_frames: int


def _stft(x: np.ndarray, n_fft: int, hop: int, window: np.ndarray) -> tuple[np.ndarray, list[int]]:
    pad = n_fft // 2
    padded = np.pad(x, (pad, pad))
    starts = list(range(0, max(1, len(padded) - n_fft + 1), hop))
    if not starts or starts[-1] + n_fft < len(padded):
        starts.append(max(0, len(padded) - n_fft))
    frames = np.stack([np.fft.rfft(padded[s:s+n_fft] * window) for s in starts])
    return frames, starts


def mmse_log_nr(signal: np.ndarray, noise_reference: np.ndarray, sample_rate: int,
                *, fft_size: int = 2048, overlap: float = 0.75,
                strength: float = 0.85, min_gain: float = 0.12,
                decision_directed: float = 0.96,
                temporal_smoothing: float = 0.72,
                spectral_smoothing: float = 0.20,
                transient_flux: float = 2.5) -> tuple[np.ndarray, NRReport]:
    """Offline stereo log-MMSE denoiser with noise-only reference and OLA.

    The reference must contain noise without wanted programme audio. A fixed
    noise profile is used; no blind adaptation is silently inferred.
    """
    x = np.asarray(signal, dtype=np.float64)
    nr = np.asarray(noise_reference, dtype=np.float64)
    if x.ndim != 2 or x.shape[1] != 2 or nr.ndim != 2 or nr.shape[1] != 2:
        raise ValueError("signal e noise_reference devono essere array stereo Nx2")
    if len(nr) < fft_size or sample_rate < 8000 or sample_rate > 192000:
        raise ValueError("noise reference troppo corta o sample rate fuori range")
    if not np.all(np.isfinite(x)) or not np.all(np.isfinite(nr)):
        raise ValueError("segnale non finito")
    if fft_size not in (1024, 2048, 4096) or not (0.5 <= overlap < 1.0):
        raise ValueError("geometria STFT non supportata")
    if not (0.0 <= strength <= 1.0 and 0.02 <= min_gain <= 1.0):
        raise ValueError("parametri NR fuori range")
    if not (0.0 <= decision_directed <= 1.0 and 0.0 <= temporal_smoothing <= 1.0
            and 0.0 <= spectral_smoothing <= 0.5 and transient_flux > 1.0):
        raise ValueError("smoothing/decision-directed/transient fuori range")
    hop = int(round(fft_size * (1.0 - overlap)))
    if hop < 1:
        raise ValueError("hop non valido")

    # Periodic sqrt-Hann analysis/synthesis gives stable 4-way overlap at 75%.
    win = np.sqrt(np.maximum(np.hanning(fft_size + 1)[:-1], 0.0))
    noise_psd = np.zeros((2, fft_size // 2 + 1), dtype=np.float64)
    for ch in range(2):
        nframes, _ = _stft(nr[:, ch], fft_size, hop, win)
        noise_psd[ch] = np.mean(np.abs(nframes) ** 2, axis=0) + 1e-15

    out = np.zeros_like(x)
    norm = np.zeros(len(x), dtype=np.float64)
    gains_seen: list[np.ndarray] = []
    transient_count = 0
    for ch in range(2):
        frames, starts = _stft(x[:, ch], fft_size, hop, win)
        prev_gain = np.ones(fft_size // 2 + 1, dtype=np.float64)
        prev_gamma = np.ones_like(prev_gain)
        prev_energy = 1e-20
        for fi, (spec, start) in enumerate(zip(frames, starts)):
            power = np.abs(spec) ** 2
            # Mild frequency smoothing of the noise estimate; preserve edges.
            smooth_noise = (np.pad(noise_psd[ch], (1, 1), mode="edge")[:-2] * spectral_smoothing
                            + noise_psd[ch] * (1.0 - 2.0 * spectral_smoothing)
                            + np.pad(noise_psd[ch], (1, 1), mode="edge")[2:] * spectral_smoothing)
            gamma = power / np.maximum(smooth_noise, 1e-15)
            xi = decision_directed * (prev_gain ** 2) * prev_gamma + (1.0 - decision_directed) * np.maximum(gamma - 1.0, 0.0)
            v = np.maximum((xi / (1.0 + xi)) * gamma, 1e-8)
            # Ephraim-Malah log-MMSE gain, bounded for numerical safety.
            g = (xi / (1.0 + xi)) * np.exp(0.5 * np.minimum(exp1(v), 40.0))
            g = np.clip(g, min_gain, 1.0)
            # Positive broadband energy flux marks transients; relax smoothing.
            energy = float(np.mean(power))
            is_transient = energy > max(prev_energy * transient_flux, 1e-18)
            if is_transient:
                transient_count += 1
                sm = 0.15
                g = np.maximum(g, min_gain * 1.75)
            else:
                sm = temporal_smoothing
            g = sm * prev_gain + (1.0 - sm) * g
            # Strength 0 is bypass; strength 1 applies the full MMSE estimate.
            g = 1.0 - strength * (1.0 - g)
            clean_spec = spec * g
            frame = np.fft.irfft(clean_spec, n=fft_size) * win
            src_lo = max(0, start - fft_size // 2)
            src_hi = min(len(x), start + fft_size - fft_size // 2)
            if src_hi > src_lo:
                f_lo = src_lo - (start - fft_size // 2)
                f_hi = f_lo + (src_hi - src_lo)
                out[src_lo:src_hi, ch] += frame[f_lo:f_hi]
                norm[src_lo:src_hi] += (win[f_lo:f_hi] ** 2) / 2.0
            prev_gain = g
            prev_gamma = gamma
            prev_energy = max(energy, 1e-20)
            gains_seen.append(g)
    # Each channel contributes the same window-square normalization; accumulated twice.
    out /= np.maximum(norm[:, None], 1e-12)
    gain_stack = np.concatenate(gains_seen) if gains_seen else np.ones(1)
    report = NRReport(
        algorithm="Ephraim-Malah log-MMSE (fixed noise profile; experimental)",
        fft_size=fft_size, hop_size=hop, overlap_percent=int(round(overlap * 100)),
        estimated_latency_ms=1000.0 * fft_size / sample_rate,
        input_rms=float(np.sqrt(np.mean(x * x))) if x.size else 0.0,
        output_rms=float(np.sqrt(np.mean(out * out))) if out.size else 0.0,
        gain_min=float(np.min(gain_stack)), gain_mean=float(np.mean(gain_stack)),
        transient_frames=transient_count,
    )
    return out, report


def quantize_pcm(signal: np.ndarray, bits: int = 24, *, dither: DitherMode = "tpdf",
                 noise_shape: NoiseShape = "off", seed: int = 12345) -> tuple[np.ndarray, dict]:
    """Deterministic offline PCM quantizer; returns int64 codes and metrics."""
    x = np.asarray(signal, dtype=np.float64)
    if x.ndim != 2 or x.shape[1] != 2 or bits not in (16, 24, 32):
        raise ValueError("richiesto stereo Nx2 e profondità 16/24/32")
    if dither not in ("off", "tpdf", "hp_tpdf") or noise_shape not in ("off", "ns1", "ns2"):
        raise ValueError("profilo dither/noise shaping non supportato")
    if not np.all(np.isfinite(x)):
        raise ValueError("segnale non finito")
    scale = float(2 ** (bits - 1))
    lo, hi = -scale, scale - 1
    qout = np.empty(x.shape, dtype=np.int64)
    rngs = [np.random.Generator(np.random.PCG64(np.random.SeedSequence([seed, ch]))) for ch in range(2)]
    prev_dither = np.zeros(2, dtype=np.float64)
    e1 = np.zeros(2, dtype=np.float64)
    e2 = np.zeros(2, dtype=np.float64)
    clipped = 0
    for i in range(len(x)):
        for ch in range(2):
            v = x[i, ch] * scale
            if dither != "off":
                raw = rngs[ch].random() - 0.5 + rngs[ch].random() - 0.5
                if dither == "hp_tpdf":
                    d = (raw - prev_dither[ch]) * (1.0 / np.sqrt(2.0))
                    prev_dither[ch] = raw
                else:
                    d = raw
                v += d
            if noise_shape == "ns1":
                v -= e1[ch]
            elif noise_shape == "ns2":
                v += -2.0 * e1[ch] + e2[ch]
            clipped_now = v > hi or v < lo
            if clipped_now:
                clipped += 1
                v = min(max(v, lo), hi)
            q = int(np.rint(v))  # IEEE nearest-even
            qout[i, ch] = q
            if noise_shape != "off":
                if clipped_now:
                    e1[ch] = e2[ch] = 0.0
                else:
                    err = float(np.clip(q - v, -1.0, 1.0))
                    if noise_shape == "ns2":
                        e2[ch] = e1[ch]
                    e1[ch] = err
    return qout, {"bits": bits, "dither": dither, "noise_shape": noise_shape,
                  "seed": seed, "clipped_samples": clipped,
                  "max_code": int(np.max(qout)) if qout.size else 0,
                  "min_code": int(np.min(qout)) if qout.size else 0}
