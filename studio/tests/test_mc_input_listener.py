"""MC-GUI-01 input auto-switch listener: offline contract tests.

No ALSA, no broker, no engine: the watcher state machine is driven with
injected fakes. Proves the AV-receiver behaviour fail-closed: stable new
geometry -> Guardian-compatible -> automatic apply; anything else leaves
the engine untouched (blocked event, no apply call).
"""
import os, struct, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import codec_demux as dec
import mc_input_listener as ml


def _words(data_type, payload):
    pd = len(payload) * 8 if data_type in (dec.IEC61937_AC3, dec.IEC61937_EAC3) else len(payload)
    padded = payload + (b"\x00" if len(payload) % 2 else b"")
    return [dec.SYNC1, dec.SYNC2, data_type, pd] + list(
        struct.unpack("<%dH" % (len(padded) // 2), padded))


def _ac3_words():
    head = struct.pack(">HHBB B", dec.AC3_SYNCWORD, 0, (0 << 6) | 18, 0x40,
                       (7 << 5) | (1 << 4))
    return _words(dec.IEC61937_AC3, head + bytes(800)) * 2


class ParseRunningParamsTests(unittest.TestCase):
    def test_compact_hdmi_format(self):
        self.assertEqual(ml.parse_running_stream_params("48000 Hz, 6 ch"), (48000, 6))

    def test_named_format(self):
        text = "Sample rate: 44100\nChannels: 2"
        self.assertEqual(ml.parse_running_stream_params(text), (44100, 2))

    def test_capability_only_is_not_geometry(self):
        text = "Rates: 44100 48000 96000\nFormats: S32_LE\nChannels: 2 4 6 8"
        # capability lists are ambiguous -> must not guess a running geometry
        self.assertIsNone(ml.parse_running_stream_params("Rates: 44100 48000"))


class PlanSwitchTests(unittest.TestCase):
    MC51 = {"channels": 6, "layout": "5.1", "topology": "bass_management",
            "crossover_hz": 80, "sample_rate": 48000}

    def test_matching_geometry_is_none(self):
        plan = ml.plan_switch(self.MC51, 48000, {"rate_hz": 48000, "channels": 6})
        self.assertEqual(plan["kind"], "none")

    def test_advert_stereo_switches_to_stereo_engine(self):
        plan = ml.plan_switch(self.MC51, 48000, {"rate_hz": 44100, "channels": 2})
        self.assertEqual(plan["kind"], "stereo")
        self.assertEqual(plan["capture_rate"], 44100)

    def test_rate_change_same_channels_rebuilds_mc(self):
        plan = ml.plan_switch(self.MC51, 48000, {"rate_hz": 44100, "channels": 6})
        self.assertEqual(plan["kind"], "mc")
        self.assertEqual(plan["mc"]["sample_rate"], 44100)
        self.assertEqual(plan["mc"]["topology"], "bass_management")

    def test_operator_forced_layout_preserved_on_rate_change(self):
        # Operator forced output layout "2.2" (4ch): on a container rate
        # change at the same 4ch the forced layout must be preserved, not
        # relabelled to the canonical "4.0".
        current = {"channels": 4, "layout": "2.2", "topology": "identity",
                   "sample_rate": 48000}
        plan = ml.plan_switch(current, 48000, {"rate_hz": 44100, "channels": 4})
        self.assertEqual(plan["kind"], "mc")
        self.assertEqual(plan["mc"]["layout"], "2.2")
        self.assertEqual(plan["mc"]["channels"], 4)
        self.assertTrue(any("forzato" in n for n in plan["notes"]))

    def test_incoherent_forced_layout_falls_back_to_canonical(self):
        # Forced "5.1" (6ch) with a 4ch container: the forced label cannot be
        # kept coherently -> canonical label for 4ch, documented in notes,
        # never an invalid block handed to the broker.
        current = {"channels": 6, "layout": "5.1", "topology": "identity",
                   "sample_rate": 48000}
        plan = ml.plan_switch(current, 48000, {"rate_hz": 48000, "channels": 4})
        self.assertEqual(plan["kind"], "mc")
        self.assertEqual(plan["mc"]["layout"], "4.0")
        self.assertEqual(plan["mc"]["channels"], 4)

    def test_no_operator_mc_block_never_invents_topology(self):
        plan = ml.plan_switch(None, 44100, {"rate_hz": 48000, "channels": 6})
        self.assertEqual(plan["kind"], "blocked")

    def test_unsupported_channels_blocked(self):
        plan = ml.plan_switch(self.MC51, 48000, {"rate_hz": 48000, "channels": 12})
        self.assertEqual(plan["kind"], "blocked")
        self.assertIn("fallback", plan["reason"])

    def test_compressed_essence_blocks_any_switch(self):
        # MC-DEC-01: confirmed AC-3 essence is measured, never a container
        # guess. Without a qualified decode worker it must block, even when
        # the container geometry would otherwise switch to stereo.
        essence = {"codec": "ac3", "channels": 6, "layout": "5.1",
                   "sample_rate": 48000, "bursts_confirmed": 2}
        plan = ml.plan_switch(self.MC51, 48000, {"rate_hz": 44100, "channels": 2},
                              essence=essence)
        self.assertEqual(plan["kind"], "blocked")
        self.assertIn("decodifica", plan["reason"])

    def test_inconclusive_essence_probe_blocks(self):
        plan = ml.plan_switch(self.MC51, 48000, {"rate_hz": 44100, "channels": 2},
                              essence={"reason": "geometria non confermata"})
        self.assertEqual(plan["kind"], "blocked")
        self.assertIn("non conclusivo", plan["reason"])

    def test_pcm_essence_falls_through_to_container_path(self):
        essence = {"codec": "pcm", "channels": 2, "layout": "2.0",
                   "sample_rate": None, "bursts_confirmed": 0}
        plan = ml.plan_switch(self.MC51, 48000, {"rate_hz": 44100, "channels": 2},
                              essence=essence)
        self.assertEqual(plan["kind"], "stereo")

    def test_out_of_range_rate_blocked(self):
        plan = ml.plan_switch(self.MC51, 48000, {"rate_hz": 384000, "channels": 6})
        self.assertEqual(plan["kind"], "blocked")


class WatcherStateMachineTests(unittest.TestCase):
    MC51 = {"channels": 6, "layout": "5.1", "topology": "bass_management",
            "crossover_hz": 80, "sample_rate": 48000}

    def _watcher(self, observed, guardian_checks, applied):
        def guardian(plan):
            return guardian_checks
        def apply(plan):
            applied.append(plan)
            return True, "fake-apply"
        return ml.McInputWatcher(
            observe_fn=lambda: observed,
            current_fn=lambda: (dict(self.MC51), 48000),
            guardian_fn=guardian, apply_fn=apply,
            poll_s=0.1, stable_polls=3, cooldown_s=10.0, enabled=True)

    def test_stable_change_applies_once_after_debounce(self):
        applied = []
        ok = [{"id": "playback-format", "state": "compatible"},
              {"id": "capture-format", "state": "compatible"}]
        w = self._watcher({"rate_hz": 44100, "channels": 2}, ok, applied)
        self.assertIsNone(w.poll_once(now=100.0))   # poll 1: not stable yet
        self.assertIsNone(w.poll_once(now=102.0))   # poll 2: not stable yet
        ev = w.poll_once(now=104.0)                 # poll 3: stable -> apply
        self.assertEqual(ev["result"], "applied")
        self.assertEqual(ev["plan"], "stereo")
        self.assertEqual(len(applied), 1)

    def test_guardian_without_evidence_never_applies(self):
        applied = []
        nv = [{"id": "playback-format", "state": "needs-verification"},
              {"id": "capture-format", "state": "needs-verification"}]
        w = self._watcher({"rate_hz": 44100, "channels": 2}, nv, applied)
        w.poll_once(now=100.0)
        w.poll_once(now=102.0)
        ev = w.poll_once(now=104.0)
        self.assertEqual(ev["result"], "blocked")
        self.assertEqual(applied, [])

    def test_unstable_observation_never_applies(self):
        applied = []
        ok = [{"id": "playback-format", "state": "compatible"},
              {"id": "capture-format", "state": "compatible"}]
        seq = [{"rate_hz": 44100, "channels": 2}, {"rate_hz": 48000, "channels": 6},
               {"rate_hz": 44100, "channels": 2}]
        w = ml.McInputWatcher(
            observe_fn=lambda: seq.pop(0),
            current_fn=lambda: (dict(self.MC51), 48000),
            guardian_fn=lambda p: ok, apply_fn=lambda p: (applied.append(p), (True, "x"))[1],
            poll_s=0.1, stable_polls=3, cooldown_s=0.0, enabled=True)
        for t in (100.0, 102.0, 104.0):
            self.assertIsNone(w.poll_once(now=t))
        self.assertEqual(applied, [])

    def test_cooldown_blocks_immediate_reapply(self):
        applied = []
        ok = [{"id": "playback-format", "state": "compatible"},
              {"id": "capture-format", "state": "compatible"}]
        w = self._watcher({"rate_hz": 44100, "channels": 2}, ok, applied)
        for t in (100.0, 102.0, 104.0):
            last = w.poll_once(now=t)
        self.assertEqual(last["result"], "applied")
        # geometry still disagrees with current (fake never updates it):
        # next stable window inside cooldown must not re-apply
        for t in (106.0, 108.0, 110.0):
            ev = w.poll_once(now=t)
        self.assertEqual(ev["result"], "cooldown")
        self.assertEqual(len(applied), 1)

    def test_confirmed_ac3_essence_never_applies(self):
        applied = []
        ok = [{"id": "playback-format", "state": "compatible"},
              {"id": "capture-format", "state": "compatible"}]
        w = ml.McInputWatcher(
            observe_fn=lambda: {"rate_hz": 48000, "channels": 2},
            essence_fn=lambda: ml.probe_sample_words(_ac3_words()),
            current_fn=lambda: (dict(self.MC51), 48000),
            guardian_fn=lambda p: ok,
            apply_fn=lambda p: (applied.append(p), (True, "x"))[1],
            poll_s=0.1, stable_polls=2, cooldown_s=0.0, enabled=True)
        self.assertIsNone(w.poll_once(now=100.0))
        ev = w.poll_once(now=102.0)
        self.assertEqual(ev["result"], "blocked")
        self.assertEqual(ev["essence"]["codec"], "ac3")
        self.assertEqual(applied, [])
        self.assertEqual(w.snapshot()["essence"]["layout"], "5.1")

    def test_no_sample_tap_keeps_container_behaviour(self):
        # Default wiring (server essence_fn returns None): no words are
        # fabricated and the historical container path is unchanged.
        applied = []
        ok = [{"id": "playback-format", "state": "compatible"},
              {"id": "capture-format", "state": "compatible"}]
        w = self._watcher({"rate_hz": 44100, "channels": 2}, ok, applied)
        w.poll_once(now=100.0)
        w.poll_once(now=102.0)
        ev = w.poll_once(now=104.0)
        self.assertEqual(ev["result"], "applied")
        self.assertIsNone(ev["essence"])
        self.assertEqual(len(applied), 1)


class InputStreamContractTests(unittest.TestCase):
    """MC-GUI-01 autoscan feed: build_input_stream + simulated parsing."""

    def test_no_evidence_is_honest_no_signal(self):
        s = ml.build_input_stream()
        self.assertFalse(s["detected"])
        self.assertEqual(s["channels"], 0)
        self.assertEqual(s["codec"], "none")
        self.assertIsNone(s["source"])

    def test_pcm_hint_alone_is_not_a_detection(self):
        hint = {"codec": "pcm", "channels": 2, "layout": "2.0",
                "sample_rate": None, "bursts_confirmed": 0}
        s = ml.build_input_stream(essence=hint)
        self.assertFalse(s["detected"])

    def test_confirmed_essence_wins_over_container(self):
        essence = {"codec": "ac3", "channels": 6, "layout": "5.1",
                   "sample_rate": 48000, "bursts_confirmed": 2}
        s = ml.build_input_stream(observed={"rate_hz": 48000, "channels": 2},
                                  essence=essence)
        self.assertTrue(s["detected"])
        self.assertEqual(s["codec"], "ac3")
        self.assertEqual(s["channels"], 6)
        self.assertEqual(s["layout"], "5.1")
        self.assertEqual(s["source"], "essence-probe")

    def test_inconclusive_essence_is_not_detected(self):
        s = ml.build_input_stream(essence={"reason": "geometria non confermata"})
        self.assertFalse(s["detected"])
        self.assertIn("non confermata", s["reason"])

    def test_container_geometry_is_detected_pcm(self):
        s = ml.build_input_stream(observed={"rate_hz": 48000, "channels": 6})
        self.assertTrue(s["detected"])
        self.assertEqual(s["codec"], "pcm")
        self.assertEqual(s["layout"], "5.1")
        self.assertEqual(s["source"], "capture-stream")

    def test_out_of_range_container_never_detected(self):
        s = ml.build_input_stream(observed={"rate_hz": 48000, "channels": 12})
        self.assertFalse(s["detected"])

    def test_simulated_geometry_declared_and_sourced(self):
        geo, reason = ml.parse_simulated_geometry("ac3:6@48000")
        self.assertIsNone(reason)
        s = ml.build_input_stream(simulated=geo)
        self.assertTrue(s["detected"])
        self.assertEqual(s["layout"], "5.1")
        self.assertEqual(s["source"], "simulated-input")

    def test_simulated_parse_fail_closed(self):
        for bad in ("", "6", "banana", "x264:6@48000", "9@48000", "6@999"):
            geo, reason = ml.parse_simulated_geometry(bad)
            self.assertIsNone(geo, bad)
            self.assertIsNotNone(reason, bad)


if __name__ == "__main__":
    unittest.main()
