from __future__ import annotations
import numpy as np
import pytest

pytest.importorskip("scipy")
from virtual_dsp_sandbox import mmse_log_nr, quantize_pcm


def _snr(clean, observed):
    return 10.0 * np.log10(np.mean(clean * clean) / max(np.mean((clean - observed) ** 2), 1e-20))


def _band_power(x, fs, lo, hi):
    x = np.asarray(x, dtype=np.float64)
    n = len(x)
    spec = np.fft.rfft(x * np.hanning(n))
    p = np.abs(spec) ** 2
    f = np.fft.rfftfreq(n, 1 / fs)
    return float(np.sum(p[(f >= lo) & (f < hi)]))


def test_mmse_nr_requires_explicit_stereo_noise_reference_and_bypass_is_identity():
    fs = 44100
    t = np.arange(fs) / fs
    x = np.column_stack([0.1 * np.sin(2*np.pi*997*t), 0.1*np.sin(2*np.pi*997*t)])
    noise = np.random.default_rng(1).normal(0, 0.01, (fs//2, 2))
    y, report = mmse_log_nr(x, noise, fs, strength=0.0)
    assert np.max(np.abs(x-y)) < 1e-10
    assert report.fft_size == 2048 and report.hop_size == 512
    with pytest.raises(ValueError):
        mmse_log_nr(x, np.zeros((100, 2)), fs)


def test_mmse_nr_improves_snr_on_known_stationary_noise_profile():
    fs = 44100
    rng = np.random.default_rng(2026)
    t = np.arange(fs*2) / fs
    clean = np.column_stack([0.18*np.sin(2*np.pi*997*t), 0.18*np.sin(2*np.pi*997*t+0.2)])
    noise_ref = rng.normal(0, 0.015, (fs, 2))
    noisy = clean + rng.normal(0, 0.015, clean.shape)
    den, report = mmse_log_nr(noisy, noise_ref, fs)
    assert _snr(clean, den) - _snr(clean, noisy) >= 2.0
    assert np.all(np.isfinite(den))
    assert 0.02 <= report.gain_min <= 1.0
    assert report.estimated_latency_ms == pytest.approx(1000*2048/fs)


def test_tpdf_and_hp_tpdf_are_deterministic_decorrelated_and_bounded():
    zero = np.zeros((65536, 2), dtype=np.float64)
    tpdf, _ = quantize_pcm(zero, 24, dither="tpdf", seed=7)
    tpdf2, _ = quantize_pcm(zero, 24, dither="tpdf", seed=7)
    hp, _ = quantize_pcm(zero, 24, dither="hp_tpdf", seed=7)
    assert np.array_equal(tpdf, tpdf2)
    assert np.max(np.abs(tpdf)) <= 1 and np.max(np.abs(hp)) <= 1
    assert _band_power(hp[:, 0], 44100, 0, 5000) < _band_power(tpdf[:, 0], 44100, 0, 5000) * 0.65


def test_noise_shaping_reduces_low_band_error_and_resets_on_overload():
    zero = np.zeros((131072, 2), dtype=np.float64)
    flat, _ = quantize_pcm(zero, 24, dither="tpdf", noise_shape="off", seed=99)
    ns1, _ = quantize_pcm(zero, 24, dither="tpdf", noise_shape="ns1", seed=99)
    ns2, _ = quantize_pcm(zero, 24, dither="tpdf", noise_shape="ns2", seed=99)
    assert _band_power(ns1[:, 0], 44100, 0, 5000) < _band_power(flat[:, 0], 44100, 0, 5000)
    assert _band_power(ns2[:, 0], 44100, 0, 5000) < _band_power(flat[:, 0], 44100, 0, 5000)
    clipped, meta = quantize_pcm(np.full((4096, 2), 1.2), 24, dither="hp_tpdf", noise_shape="ns2", seed=3)
    assert meta["clipped_samples"] > 0
    assert np.max(clipped) == 2**23-1 and np.min(clipped) >= -(2**23)


def test_quantizer_supports_all_pcm_valid_bits_and_rejects_nonfinite():
    x = np.column_stack([np.linspace(-1.0, 1.0, 4096), np.linspace(1.0, -1.0, 4096)])
    for bits in (16, 24, 32):
        q, meta = quantize_pcm(x, bits, dither="hp_tpdf", noise_shape="ns1", seed=12)
        assert q.min() >= -(2**(bits-1)) and q.max() <= 2**(bits-1)-1
        assert meta["clipped_samples"] >= 0
    x[0, 0] = np.nan
    with pytest.raises(ValueError):
        quantize_pcm(x, 24)
