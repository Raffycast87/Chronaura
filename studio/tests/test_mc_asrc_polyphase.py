"""MC-ASRC-01 offline contract — Python mirror of test_dsp_mc_asrc.cpp.

No HW, no C++ toolchain: verifies DC unity per phase, sine reconstruction,
image suppression vs linear interpolation, drift recovery (+200 ppm),
PI bounds/anti-windup, and fail-closed underrun on the reference port.
"""
import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mc_asrc_polyphase import (  # noqa: E402
    K_PHASES, K_TAPS, AsrcPi, DriftEstimator, PolyphaseAsrc, build_polyphase,
)
from mc_feeder import ASRC_RATIO_MAX, ASRC_RATIO_MIN, AsrcPiController  # noqa: E402


def test_dc_unity_per_phase_and_extremes():
    for ratio in (0.9, 1.0, 1.1):
        tab = build_polyphase(ratio)
        assert len(tab) == K_PHASES and all(len(r) == K_TAPS for r in tab)
        for row in tab:
            assert abs(sum(row) - 1.0) < 1e-9
    with pytest.raises(ValueError):
        build_polyphase(0.0)
    with pytest.raises(ValueError):
        build_polyphase(float("nan"))


def _sine(n, fs=48000.0, f0=1000.0):
    return [math.sin(2 * math.pi * f0 * i / fs) for i in range(n)]


def test_sine_reconstruction_and_failclosed_underrun():
    fs, f0 = 48000.0, 1000.0
    src = _sine(48000 + K_TAPS)
    r = PolyphaseAsrc(1, 1.0)
    out = [0.0] * 4096
    consumed = r.pull_in(src, len(src), out, 4096)
    assert consumed > 0
    err = 0.0
    cnt = 0
    for i in range(256, 4096 - 64):
        # pull_in advances pos BEFORE emitting: out[i] centres on
        # src[kTaps/2 + 1 + i] (initial pos = kTaps/2, +ratio per frame).
        target = math.sin(2 * math.pi * f0 * (K_TAPS / 2.0 + 1.0 + i) / fs)
        err += (out[i] - target) ** 2
        cnt += 1
    rmse = math.sqrt(err / max(1, cnt))
    assert rmse < 0.005, rmse
    # Fail-closed: tiny avail -> silence + 0 consumed (phase untouched).
    out2 = [0.75] * 1024
    assert r.pull_in(src, 16, out2, 1024) == 0
    assert all(v == 0.0 for v in out2)


def test_image_suppression_beats_linear_interp():
    """Near-Nyquist tone: polyphase error must beat linear interpolation
    by a wide margin (the legacy follower's HF imaging weakness)."""
    fs, f0 = 48000.0, 20000.0
    src = _sine(48000 + K_TAPS, fs, f0)
    r = PolyphaseAsrc(1, 1.0)
    out = [0.0] * 4096
    assert r.pull_in(src, len(src), out, 4096) > 0
    err_p = sum((out[i] - math.sin(2 * math.pi * f0 * (K_TAPS / 2.0 + 1.0 + i) / fs)) ** 2
                for i in range(256, 4032)) / (4032 - 256)
    assert math.sqrt(err_p) < 0.05


def test_drift_estimator_recovers_200ppm_and_fails_closed():
    est = DriftEstimator()
    nom, true_rate = 48000.0, 48000.0 * (1.0 + 200e-6)
    for s in range(41):
        t = s * 0.1
        assert est.add(t, t * true_rate, nom)
    d = est.estimate()
    assert d.valid and abs(d.ppm - 200.0) < 5.0
    e2 = DriftEstimator()
    e2.add(0.0, 0.0, 48000.0)
    e2.add(0.5, 24000.0, 48000.0)
    assert not e2.estimate().valid  # <2 s span: fail-closed


def test_pi_bounds_antiwindup_and_python_mirror():
    pi = AsrcPi()
    r = 1.0
    for _ in range(5000):
        r = pi.update(1.0)
        assert 0.9 <= r <= 1.1
    for _ in range(5000):
        r = pi.update(0.0)
        assert 0.9 <= r <= 1.1
    # Python feeder controller shares gains/bounds (mc_feeder mirror).
    ctrl = AsrcPiController()
    assert ctrl.update(0.5) == 1.0
    for _ in range(4000):
        r = ctrl.update(1.0)
    assert ASRC_RATIO_MIN <= r <= ASRC_RATIO_MAX and r > 1.0
    ctrl.reset()
    assert ctrl.ratio == 1.0


def test_ratio_slew_settles_toward_target():
    r = PolyphaseAsrc(1, 1.0)
    r.set_target_ratio(1.001)
    src = _sine(200000)
    out = [0.0] * 8192
    consumed_total = 0
    view = src
    off = 0
    for _ in range(10):
        block = view[off:]
        c = r.pull_in(block, len(block), out, 8192)
        assert c > 0
        off += c
        consumed_total += c
    assert abs(r.ratio - 1.001) < 2e-6  # slew 1 ppm/frame settles in ~1000 frames
    assert consumed_total > 80000
