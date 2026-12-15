"""MC-LOGIC-07: steering expansion oracle tests (Pareto-admitted enhancer).

Covers: amount validation fail-closed; null-test at 0 (generated slots
identically zero, fronts passthrough); anchored centre (FL/FR never
altered by steering); generated centre = correlated part only; surrounds
bounded by source level (|allpass| = 1) and growing with amount; automatic
bypass on already-discrete input; LFE never generated; mono expansion.
No hardware, no ffmpeg.
"""
import math
import os
import statistics
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import mc_spatial_steering as sp


def _frames(n=4800, fs=48000.0):
    out = []
    for i in range(n):
        t = i / fs
        left = 0.6 * math.sin(2 * math.pi * 440 * t) + 0.2 * math.sin(2 * math.pi * 110 * t)
        right = 0.5 * math.sin(2 * math.pi * 440 * t + 0.3)
        out.append((left, right))
    return out


def _rms(rows, name, skip=480):
    vals = [r[name] for r in rows[skip:]]
    return math.sqrt(statistics.fmean([v * v for v in vals]))


class ValidationTests(unittest.TestCase):
    def test_amount_range_fail_closed(self):
        for bad in (-0.1, 1.01, float("nan"), float("inf"), "0.5", None, True):
            with self.assertRaises(ValueError):
                sp.validate_amount(bad)
        self.assertEqual(sp.validate_amount(0), 0.0)
        self.assertEqual(sp.validate_amount(1), 1.0)


class NullTests(unittest.TestCase):
    def test_amount_zero_is_exact_null(self):
        rows = sp.expand_stereo_frames(_frames(480), amount=0.0)
        for row, (left, right) in zip(rows, _frames(480)):
            self.assertEqual(row["FL"], left)
            self.assertEqual(row["FR"], right)
            for ch in ("FC", "SL", "SR"):
                self.assertEqual(row[ch], 0.0)

    def test_amount_positive_generates_and_anchors_fronts(self):
        frames = _frames()
        rows = sp.expand_stereo_frames(frames, amount=1.0)
        for row, (left, right) in zip(rows, frames):
            self.assertEqual(row["FL"], left)   # anchored: fronts untouched
            self.assertEqual(row["FR"], right)
        self.assertGreater(_rms(rows, "FC"), 0.05)
        self.assertGreater(_rms(rows, "SL"), 0.05)
        self.assertGreater(_rms(rows, "SR"), 0.05)

    def test_generated_centre_is_correlated_part(self):
        # Identical L/R -> side == 0 -> surrounds silent, centre = amount*L.
        frames = [(0.5, 0.5)] * 2400
        rows = sp.expand_stereo_frames(frames, amount=0.8)
        tail = rows[-100:]
        self.assertAlmostEqual(tail[0]["FC"], 0.8 * 0.5, places=9)
        for row in tail:
            self.assertAlmostEqual(row["SL"], 0.0, places=9)
            self.assertAlmostEqual(row["SR"], 0.0, places=9)

    def test_surround_energy_grows_with_amount_and_bounded(self):
        frames = _frames()
        r25 = _rms(sp.expand_stereo_frames(frames, amount=0.25), "SL")
        r100 = _rms(sp.expand_stereo_frames(frames, amount=1.0), "SL")
        self.assertGreater(r100, r25 * 3.0)
        src = math.sqrt(statistics.fmean([((l - r) / 2) ** 2 for l, r in frames[480:]]))
        self.assertLessEqual(r100, src * math.sqrt(0.5) * 1.01)


class BypassTests(unittest.TestCase):
    def test_discrete_input_bypassed_automatically(self):
        mask51 = sum(1 << s for s in (sp.FL, sp.FR, sp.FC, sp.LFE, sp.SL, sp.SR))
        self.assertFalse(sp.spatial_active(1.0, mask51, "5.1"))
        mask20 = (1 << sp.FL) | (1 << sp.FR)
        self.assertTrue(sp.spatial_active(1.0, mask20, "5.1"))
        self.assertFalse(sp.spatial_active(1.0, mask20, "2.0"))
        self.assertFalse(sp.spatial_active(0.0, mask20, "5.1"))

    def test_lfe_never_generated(self):
        rows = sp.expand_stereo_frames(_frames(480), amount=1.0, profile="5.1")
        for row in rows:
            self.assertEqual(row["LFE"], 0.0)

    def test_mono_expansion_fills_fronts(self):
        expander = sp.SteeringExpander(1.0)
        bus = [0.0] * 8
        bus[sp.FL] = 0.4
        out = expander.process_frame(bus, 1 << sp.FL)
        self.assertEqual(out[sp.FR], 0.4)
        self.assertEqual(out[sp.FC], 0.4)


if __name__ == "__main__":
    unittest.main()
