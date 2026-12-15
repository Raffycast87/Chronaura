"""MC-GUI-01: multichannel staged validation + Guardian branch.

Proves the additive contract: stereo payloads are untouched, invalid MC
blocks are rejected fail-closed with a readable reason, and the Guardian
selects MC required formats only when a validated 'mc' block is present.
"""
import os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import hardware_advisor as ha
import mc_router
import multichannel as mc


class ValidateMcBlockTests(unittest.TestCase):
    def test_valid_51_bass_management(self):
        norm, reason = mc.validate_mc_block({
            "channels": 6, "layout": "5.1", "topology": "bass_management",
            "crossover_hz": 80, "lfe_gain_db": -3,
            "channel_gain_db": {"0": -1.5}, "channel_delay_samples": {"2": 12}})
        self.assertIsNone(reason)
        self.assertEqual(norm["channels"], 6)
        self.assertEqual(norm["crossover_hz"], 80.0)
        self.assertEqual(norm["channel_gain_db"], {0: -1.5})
        self.assertEqual(norm["channel_delay_samples"], {2: 12})

    def test_valid_identity_4ch(self):
        norm, reason = mc.validate_mc_block({"channels": 4, "topology": "identity"})
        self.assertIsNone(reason)
        self.assertEqual(norm["topology"], "identity")
        self.assertIsNone(norm["crossover_hz"])

    def test_two_channels_refused_to_mc_engine(self):
        norm, reason = mc.validate_mc_block({"channels": 2})
        self.assertIsNone(norm)
        self.assertIn("stereo", reason)

    def test_unknown_key_rejected(self):
        norm, reason = mc.validate_mc_block({"channels": 6, "decoder": "dolby"})
        self.assertIsNone(norm)
        self.assertIn("sconosciute", reason)

    def test_bass_management_requires_51(self):
        norm, reason = mc.validate_mc_block(
            {"channels": 4, "topology": "bass_management"})
        self.assertIsNone(norm)
        self.assertIn("channels=6", reason)

    def test_gain_out_of_range_rejected(self):
        norm, reason = mc.validate_mc_block(
            {"channels": 6, "channel_gain_db": {"0": 30.0}})
        self.assertIsNone(norm)
        self.assertIn("fuori range", reason)

    def test_delay_out_of_range_rejected(self):
        norm, reason = mc.validate_mc_block(
            {"channels": 6, "channel_delay_samples": {"5": 9000}})
        self.assertIsNone(norm)
        self.assertIn("fuori range", reason)

    def test_non_dict_rejected(self):
        norm, reason = mc.validate_mc_block("5.1")
        self.assertIsNone(norm)
        self.assertIn("oggetto JSON", reason)

    def test_operator_forced_layouts_valid(self):
        # The operator forces the output layout (e.g. 2.2/3.2/5.2/6.1/7.0):
        # base+sub must equal channels; valid pairs are accepted identity.
        for layout, ch in (("2.2", 4), ("2.1", 3), ("3.2", 5), ("4.2", 6),
                           ("5.0", 5), ("5.2", 7), ("6.1", 7), ("7.0", 7)):
            norm, reason = mc.validate_mc_block(
                {"channels": ch, "layout": layout, "topology": "identity"})
            self.assertIsNone(reason, layout)
            self.assertEqual(norm["layout"], layout)

    def test_layout_channels_mismatch_rejected(self):
        # Forced layout incoherent with the channel count is fail-closed:
        for layout, ch in (("2.2", 3), ("5.1", 5), ("3.0", 6), ("7.1", 7)):
            norm, reason = mc.validate_mc_block(
                {"channels": ch, "layout": layout, "topology": "identity"})
            self.assertIsNone(norm, layout)
            self.assertIn("incoerente", reason)

    def test_layout_72_out_of_range_rejected(self):
        # 7.2 = 9 channels > MC max (8): never a silent clamp.
        norm, reason = mc.validate_mc_block(
            {"channels": 8, "layout": "7.2", "topology": "identity"})
        self.assertIsNone(norm)
        self.assertIn("non supportato", reason)


class RenderTests(unittest.TestCase):
    def test_render_bass_management_line(self):
        norm, _ = mc.validate_mc_block({
            "channels": 6, "topology": "bass_management", "crossover_hz": 90,
            "lfe_gain_db": -3, "channel_delay_samples": {"1": 5}})
        line = mc.render_mc_config_line(norm)
        self.assertTrue(line.startswith("mc = channels=6"))
        self.assertIn("bass_management=1", line)
        self.assertIn("crossover_hz=90", line)
        self.assertIn("lfe_gain_db=-3", line)
        self.assertIn("ch1_delay=5", line)

    def test_render_downmix_line(self):
        norm, _ = mc.validate_mc_block({"channels": 6, "topology": "downmix_stereo"})
        self.assertIn("downmix=stereo", mc.render_mc_config_line(norm))


class GuardianMcBranchTests(unittest.TestCase):
    STEREO_CFG = {"path_mode": "fir", "output_mode": "pcm", "capture_rate": 44100,
                  "oversampling": 8, "pcm_container_bits": 32}
    MC_CFG = {"capture_rate": 48000, "mc": {"channels": 6, "layout": "5.1",
                                            "topology": "bass_management",
                                            "crossover_hz": 80}}

    def test_no_mc_block_keeps_stereo_map(self):
        self.assertIsNone(ha.required_mc_formats(self.STEREO_CFG))
        self.assertEqual(ha.required_playback_format(self.STEREO_CFG)["rate_hz"], 352800)

    def test_invalid_mc_block_falls_back_to_none_not_silence(self):
        # An invalid MC block must never produce MC required formats: the
        # staged validator rejects it before apply; the Guardian branch
        # stays inactive rather than inventing a format map.
        cfg = {"capture_rate": 48000, "mc": {"channels": 2}}
        self.assertIsNone(ha.required_mc_formats(cfg))

    def test_mc_required_formats_channels(self):
        playback, capture = ha.required_mc_formats(self.MC_CFG)
        self.assertEqual(playback["format"], "S32_LE")
        self.assertEqual(playback["rate_hz"], 48000)
        self.assertEqual(playback["channels"], 6)
        self.assertEqual(playback["kind"], "mc-pcm")
        self.assertEqual(capture["format"], "S16_LE")
        self.assertEqual(capture["channels"], 6)

    def test_mc_downmix_playback_is_stereo(self):
        cfg = {"capture_rate": 44100,
               "mc": {"channels": 6, "topology": "downmix_stereo"}}
        playback, capture = ha.required_mc_formats(cfg)
        self.assertEqual(playback["channels"], 2)
        self.assertEqual(capture["channels"], 6)

    def test_mc_format_guardian_check_states(self):
        playback, _ = ha.required_mc_formats(self.MC_CFG)
        probed_ok = {"formats": {"S32_LE"}, "rates": {48000},
                     "source": "/proc/asound/card0/stream0"}
        chk = ha._format_guardian_check("playback-format", playback, probed_ok, "Playback")
        self.assertEqual(chk["state"], "compatible")
        probed_bad = {"formats": {"S16_LE"}, "rates": {48000},
                      "source": "/proc/asound/card9/stream0"}
        chk = ha._format_guardian_check("playback-format", playback, probed_bad, "Playback")
        self.assertEqual(chk["state"], "incompatible")
        chk = ha._format_guardian_check("playback-format", playback, None, "Playback")
        self.assertEqual(chk["state"], "needs-verification")


class TestStereoDownmixTo2_0(unittest.TestCase):
    """MC-ROUTE-01: standard multichannel -> forced 2.0 via explicit matrix.

    Coefficients are the declared Lo/Ro folds already used by UniversalDsp
    kStereo20 (side -3 dB, LFE 1.0, overall x0.55 norm), folded into the
    explicit matrix so the real McDsp engine consumes the same numbers.
    """

    def _block(self, source, **kw):
        block, reason, notes = mc_router.matrix_mc_block(source, "2.0", **kw)
        self.assertIsNone(reason, f"{source}->2.0 rejected: {reason}")
        self.assertEqual(block["layout"], "2.0")
        self.assertEqual(block["output_channels"], 2)
        return block, notes

    def test_5_1_to_2_0_declared_folds_and_norm(self):
        block, notes = self._block("5.1")
        side = 0.55 / (2 ** 0.5)
        # src order (layout_names): FL FR C SL SR LFE
        expected = [
            [0.55, 0.0, side, side, 0.0, 0.55],
            [0.0, 0.55, side, 0.0, side, 0.55],
        ]
        for r in range(2):
            for c in range(6):
                self.assertAlmostEqual(block["matrix_high"][r][c],
                                       expected[r][c], places=12)
        self.assertTrue(any("ripiegato" in n for n in notes))
        self.assertTrue(any("x0.55" in n for n in notes))

    def test_7_1_and_3_0_and_5_0_to_2_0(self):
        # 7.1 src: FL FR C SL SR Lrs Rrs LFE -> rears fold 0.7071/side each
        block, _ = self._block("7.1")
        side = 0.55 / (2 ** 0.5)
        self.assertAlmostEqual(block["matrix_high"][0][2], side, places=12)  # C->L
        self.assertAlmostEqual(block["matrix_high"][0][5], side, places=12)  # Lrs->L
        self.assertAlmostEqual(block["matrix_high"][1][6], side, places=12)  # Rrs->R
        self.assertAlmostEqual(block["matrix_high"][0][7], 0.55, places=12)  # LFE->L
        # 3.0 src: FL FR C
        block, _ = self._block("3.0")
        self.assertAlmostEqual(block["matrix_high"][0][2], side, places=12)
        self.assertAlmostEqual(block["matrix_high"][1][2], side, places=12)
        # 5.0 src: FL FR C SL SR (no LFE to fold)
        block, _ = self._block("5.0")
        self.assertAlmostEqual(block["matrix_high"][0][3], side, places=12)  # SL->L
        self.assertAlmostEqual(block["matrix_high"][1][4], side, places=12)  # SR->R

    def test_2_0_rejects_bass_management_and_invalid_sources(self):
        block, reason, _ = mc_router.matrix_mc_block(
            "5.1", "2.0", crossover_hz=80.0)
        self.assertIsNone(block)
        self.assertIn("bass management", reason)
        block, reason, _ = mc_router.matrix_mc_block("9.9", "2.0")
        self.assertIsNone(block)

    def test_validator_accepts_2_0_only_as_matrix_destination(self):
        block, _ = self._block("5.1")
        norm, reason = mc.validate_mc_block(block)
        self.assertIsNone(reason)
        self.assertEqual(norm["output_channels"], 2)
        self.assertEqual(norm["layout"], "2.0")
        # Rendered engine tokens: explicit matrix, no hidden defaults.
        line = mc.render_mc_config_line(norm)
        self.assertIn("output_channels=2", line)
        self.assertIn("mh0_0=", line)
        # Guardian mirror: playback needs a 2-channel S32_LE device.
        playback, capture = ha.required_mc_formats({"mc": norm})
        self.assertEqual(playback["channels"], 2)
        self.assertEqual(playback["format"], "S32_LE")
        self.assertEqual(capture["channels"], 6)
        # 2.0 as identity layout stays forbidden (stereo engine owns it).
        norm2, reason2 = mc.validate_mc_block(
            {"channels": 2, "layout": "2.0", "topology": "identity"})
        self.assertIsNone(norm2)
        self.assertIn("stereo qualificato", reason2)
        # 2.0 with a wrong output count is rejected.
        bad = dict(block); bad["output_channels"] = 3
        bad["matrix_high"] = [row[:] for row in block["matrix_high"]] + [[0.0] * 6]
        bad["matrix_low"] = [[0.0] * 6 for _ in range(3)]
        norm3, reason3 = mc.validate_mc_block(bad)
        self.assertIsNone(norm3)
        self.assertIn("incoerente", reason3)


if __name__ == "__main__":
    unittest.main()
