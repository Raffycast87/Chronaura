"""MC-LOGIC-07: Python oracle for the Pareto-admitted steering expansion.

Mirror of the steering stage in
``dsp-evolution/src/dsp_mc_universal.hpp`` (``spatial_amount`` in
``UniversalConfig``): stereo/mono -> discrete profile expansion with the
fronts untouched (anchored centre), generated centre = correlated part
only, generated surrounds = side signal decorrelated by one 1st-order
allpass (|H| = 1, so a generated surround can never exceed its source
level). ``spatial_amount == 0`` is the exact null (historic behaviour);
already-discrete input (>= 3 mask slots) is bypassed automatically.

This module is the numeric oracle: the C++ core must match it sample by
sample once built on Linux/VM42. No hardware, no preset names, no
realtime contract -- pure offline reference used by the unit tests.
"""
from __future__ import annotations

import math

# Canonical bus slots (mirror of ca::mc::uni::BusChannel).
FL, FR, FC, LFE, BL, BR, SL, SR = range(8)
BUS_NAMES = ("FL", "FR", "FC", "LFE", "BL", "BR", "SL", "SR")
PROFILES = {
    "5.1": (FL, FR, FC, LFE, SL, SR),
    "7.1": (FL, FR, FC, LFE, BL, BR, SL, SR),
}
ALLPASS_FC_HZ = 700.0


def _allpass_coeff(fs, fc=ALLPASS_FC_HZ):
    w = 2.0 * math.pi * fc / fs
    tn = math.tan(w * 0.5)
    a = (1.0 - tn) / (1.0 + tn)
    return -a, 1.0, a  # b0, b1, a1 (a2 unused in the 1st-order form)


class Allpass1:
    """1st-order allpass y = -a*x + x1 + a*y1, |H| = 1."""

    def __init__(self, fs, fc=ALLPASS_FC_HZ):
        self.b0, self.b1, self.a1 = _allpass_coeff(fs, fc)
        self.x1 = 0.0
        self.y1 = 0.0

    def reset(self):
        self.x1 = 0.0
        self.y1 = 0.0

    def run(self, x):
        y = self.b0 * x + self.b1 * self.x1 + self.a1 * self.y1
        self.x1 = x
        self.y1 = y
        return y


def validate_amount(amount):
    if (isinstance(amount, bool) or not isinstance(amount, (int, float))
            or not math.isfinite(float(amount)) or not (0.0 <= float(amount) <= 1.0)):
        raise ValueError(f"spatial_amount fuori range (0..1): {amount!r}")
    return float(amount)


def spatial_active(amount, mask, profile_kind):
    """Mirror of UniversalDsp::spatial_active()."""
    if not validate_amount(amount) > 0.0:
        return False
    if profile_kind not in ("5.1", "7.1", "custom"):
        return False
    n = bin(int(mask) & 0xFF).count("1")
    return 1 <= n <= 2


class SteeringExpander:
    """Stateful mirror of the C++ steering stage (bus -> bus, canonical)."""

    def __init__(self, amount=0.0, fs=48000.0):
        self.amount = validate_amount(amount)
        self.fs = float(fs)
        self._ap = [Allpass1(self.fs) for _ in range(4)]  # BL BR SL SR

    def reset(self):
        for ap in self._ap:
            ap.reset()

    def process_frame(self, bus, mask):
        """Apply steering to one canonical 8-slot frame; returns new bus."""
        out = list(bus)
        amt = self.amount
        fl = bool(mask & (1 << FL))
        fr = bool(mask & (1 << FR))
        if fl and fr:
            mid = 0.5 * (out[FL] + out[FR])
            side = 0.5 * (out[FL] - out[FR])
            if not mask & (1 << FC):
                out[FC] = amt * mid
            g = amt * math.sqrt(0.5)
            if not mask & (1 << SL):
                out[SL] = g * self._ap[2].run(side)
            if not mask & (1 << SR):
                out[SR] = -g * self._ap[3].run(side)
            if not mask & (1 << BL):
                out[BL] = g * self._ap[0].run(out[FL])
            if not mask & (1 << BR):
                out[BR] = g * self._ap[1].run(out[FR])
        elif fl or fr:
            mono = out[FL] if fl else out[FR]
            if not mask & (1 << FL):
                out[FL] = mono
            if not mask & (1 << FR):
                out[FR] = mono
            if not mask & (1 << FC):
                out[FC] = amt * mono
            g = amt * math.sqrt(0.5)
            if not mask & (1 << SL):
                out[SL] = g * self._ap[2].run(mono)
            if not mask & (1 << SR):
                out[SR] = -g * self._ap[3].run(mono)
            if not mask & (1 << BL):
                out[BL] = g * self._ap[0].run(mono)
            if not mask & (1 << BR):
                out[BR] = g * self._ap[1].run(mono)
        return out


def expand_stereo_frames(frames, *, amount, fs=48000.0, profile="5.1"):
    """Stereo frames [(L, R), ...] -> discrete profile frames (dicts).

    Null contract: amount == 0 -> FC/SL/SR/BL/BR identically 0.0 and
    FL/FR passthrough (fronts anchored). LFE is never generated (no
    bass management invented here; crossover owns that, separately).
    """
    validate_amount(amount)
    if profile not in PROFILES:
        raise ValueError(f"profilo non discreto: {profile!r}")
    expander = SteeringExpander(amount, fs)
    mask = (1 << FL) | (1 << FR)
    rows = []
    for left, right in frames:
        bus = [0.0] * 8
        bus[FL], bus[FR] = float(left), float(right)
        out = expander.process_frame(bus, mask) if spatial_active(amount, mask, profile) else bus
        rows.append({BUS_NAMES[s]: out[s] for s in PROFILES[profile]})
    return rows
