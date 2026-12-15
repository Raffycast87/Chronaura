"""Multichannel ASRC polyphase kernel (MC-ASRC-01) — Python reference port.

Faithful mirror of ``dsp-evolution/src/dsp_mc_asrc.hpp`` for offline numeric
qualification (no C++ toolchain on this host); the C++ contract test
``dsp-evolution/tests/test_dsp_mc_asrc.cpp`` remains the Linux/VM42 gate.
Stdlib only. Realtime kernel remains the C++ header (MC-ENG-02 follower).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

K_PHASES = 256
K_TAPS = 64
K_KAISER_BETA = 8.6
K_CUTOFF_GUARD = 0.92
K_RATIO_MIN, K_RATIO_MAX = 0.9, 1.1
K_SLEW_PER_FRAME = 1.0e-6


def i0_series(x: float) -> float:
    s = 1.0
    term = 1.0
    y = (x * 0.5) * (x * 0.5)
    for k in range(1, 32):
        term *= y / (k * k)
        s += term
    return s


def build_polyphase(ratio: float, beta: float = K_KAISER_BETA):
    """256x64 tap table, DC unity per phase. Raises ValueError fail-closed."""
    if not math.isfinite(ratio) or ratio <= 0.0 or not math.isfinite(beta):
        raise ValueError("ratio/beta non validi")
    cut = K_CUTOFF_GUARD * min(1.0, ratio) * 0.5
    den = i0_series(beta)
    pi = math.pi
    table = []
    for p in range(K_PHASES):
        frac = p / K_PHASES
        row, total = [], 0.0
        for j in range(K_TAPS):
            n = j - K_TAPS * 0.5 + frac
            u = n / (K_TAPS * 0.5)
            w = i0_series(beta * math.sqrt(max(0.0, 1.0 - u * u))) / den if -1.0 < u < 1.0 else 0.0
            h = 2.0 * cut if abs(n) < 1e-12 else math.sin(2.0 * pi * cut * n) / (pi * n)
            row.append(h * w)
            total += row[-1]
        if total == 0.0 or not math.isfinite(total):
            raise ValueError("tabella polifase degenere")
        table.append([v / total for v in row])
    return table


class PolyphaseAsrc:
    """Streaming resampler with the C++ caller contract (fail-closed).

    ``src`` is a flat interleaved float sequence (stride == channels);
    ``pull_in`` returns input frames the caller may safely discard.
    """

    def __init__(self, channels: int = 1, ratio: float = 1.0):
        if channels <= 0 or channels > 16:
            raise ValueError("canali fuori range (1..16)")
        self.channels = channels
        self.table = build_polyphase(ratio)
        self.ratio = ratio
        self.target = ratio
        self.pos = K_TAPS * 0.5
        self.configured = True

    def set_target_ratio(self, r: float) -> None:
        if math.isfinite(r):
            self.target = min(K_RATIO_MAX, max(K_RATIO_MIN, r))

    def group_delay_frames(self) -> float:
        return float(K_TAPS)

    def pull_in(self, src, avail: int, dst: list, frames: int) -> int:
        if not self.configured or src is None or dst is None or self.channels == 0:
            return 0
        p, r = self.pos, self.ratio  # simulate first: never partial-emit
        for _ in range(frames):
            d = max(-K_SLEW_PER_FRAME, min(K_SLEW_PER_FRAME, self.target - r))
            r += d
            p += r
            if p + K_TAPS * 0.5 > avail:
                for i in range(frames * self.channels):
                    dst[i] = 0.0
                return 0
        ch = self.channels
        for f in range(frames):
            d = max(-K_SLEW_PER_FRAME, min(K_SLEW_PER_FRAME, self.target - self.ratio))
            self.ratio += d
            self.pos += self.ratio
            fl = math.floor(self.pos)
            ph = min(K_PHASES - 1, int((self.pos - fl) * K_PHASES))
            taps = self.table[ph]
            start = fl - K_TAPS // 2
            for c in range(ch):
                acc = 0.0
                for t in range(K_TAPS):
                    idx = start + t
                    acc += taps[t] * (0.0 if idx < 0 else src[idx * ch + c])
                dst[f * ch + c] = acc if math.isfinite(acc) else 0.0
        discard_l = math.floor(self.pos) - K_TAPS // 2 + 1
        discard = discard_l if discard_l > 0 else 0
        self.pos -= discard
        return discard


@dataclass
class DriftEstimate:
    valid: bool = False
    ppm: float = 0.0
    residual_rms_s: float = 0.0
    span_s: float = 0.0
    samples: int = 0


class DriftEstimator:
    """LS clock-drift estimator; valid only >=2 s span, residual <5 ms,
    |ppm| < 5000 (otherwise keep ratio = 1.0, fail-closed)."""

    K_MAX = 4096

    def __init__(self):
        self._ts: list[float] = []
        self._fr: list[float] = []
        self._nom = 48000.0

    def reset(self) -> None:
        self._ts.clear()
        self._fr.clear()

    def add(self, t: float, frames: float, nominal: float) -> bool:
        if (len(self._ts) >= self.K_MAX or not math.isfinite(t)
                or not math.isfinite(frames) or not nominal > 0):
            return False
        if self._ts and (t <= self._ts[-1] or frames <= self._fr[-1]):
            return False
        self._ts.append(t)
        self._fr.append(frames)
        self._nom = nominal
        return True

    def estimate(self) -> DriftEstimate:
        e = DriftEstimate(samples=len(self._ts))
        n = len(self._ts)
        if n < 2:
            return e
        e.span_s = self._ts[-1] - self._ts[0]
        if e.span_s < 2.0:
            return e
        mt = sum(self._ts) / n
        mf = sum(self._fr) / n
        stt = sum((t - mt) ** 2 for t in self._ts)
        stf = sum((t - mt) * (f - mf) for t, f in zip(self._ts, self._fr))
        if stt <= 0:
            return e
        slope = stf / stt
        rss = sum((f - (mf + slope * (t - mt))) ** 2 for t, f in zip(self._ts, self._fr))
        e.residual_rms_s = math.sqrt(rss / n) / self._nom
        e.ppm = (slope - self._nom) / self._nom * 1e6
        e.valid = bool(e.residual_rms_s < 0.005 and math.isfinite(e.ppm) and abs(e.ppm) < 5000.0)
        return e


class AsrcPi:
    """PI on ring fill, conditional-integration anti-windup (C++ mirror)."""

    KP, KI, TARGET, SLEW = 0.02, 0.0005, 0.5, 0.001

    def __init__(self):
        self._integ = 0.0
        self._ratio = 1.0

    def reset(self) -> None:
        self._integ = 0.0
        self._ratio = 1.0

    def ratio(self) -> float:
        return self._ratio

    def update(self, fill: float) -> float:
        err = min(1.0, max(0.0, fill)) - self.TARGET
        des = 1.0 + self.KP * err + self._integ
        if not ((des > K_RATIO_MAX and err > 0.0) or (des < K_RATIO_MIN and err < 0.0)):
            self._integ += self.KI * err
        des = min(K_RATIO_MAX, max(K_RATIO_MIN, 1.0 + self.KP * err + self._integ))
        self._ratio += max(-self.SLEW, min(self.SLEW, des - self._ratio))
        return self._ratio


__all__ = ["K_PHASES", "K_TAPS", "K_KAISER_BETA", "K_CUTOFF_GUARD",
           "build_polyphase", "i0_series", "PolyphaseAsrc",
           "DriftEstimator", "DriftEstimate", "AsrcPi"]

