"""MC-DEC-01 / MC-ROUTE-01: IEC61937 demux probe + professional routing.

Offline, hardware-free evidence: synthetic bursts (Pa/Pb/Pc/Pd + payload)
feed codec_demux; the resulting geometries drive mc_router into validated
mc blocks (multichannel.validate_mc_block + render line). No ALSA, no
decoder backend, no hardware involved.
"""
import math
import os
import struct
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import codec_demux as dec
import mc_router as router
import multichannel as mc


def burst_words(data_type, payload):
    """LE 16-bit subframe words of one IEC61937 burst."""
    pd = len(payload) * 8 if data_type in (dec.IEC61937_AC3, dec.IEC61937_EAC3) else len(payload)
    words = [dec.SYNC1, dec.SYNC2, data_type, pd]
    padded = payload + (b"\x00" if len(payload) % 2 else b"")
    return words + list(struct.unpack("<%dH" % (len(padded) // 2), padded))


def ac3_payload(acmod=7, lfe=1, fscod=0, frmsizecod=18, body_len=800):
    # ATSC A/52 syncframe: syncword(2) crc1(2) fscod/frmsizecod at byte 4,
    # bsid/bsmod at byte 5, bsi1 acmod/lfeon at byte 6.
    # frmsizecod=18 @48k -> 384 words = 768 B frame (bitrate 384 kbit/s).
    b4 = (fscod << 6) | (frmsizecod & 0x3F)
    b6 = (acmod << 5) | (lfe << 4)
    head = struct.pack(">HHBB B", dec.AC3_SYNCWORD, 0, b4, 0x40, b6)
    return head + bytes(body_len)


def dts_payload(nuas=5, lfe=0, sr_code=10, frame_bits=0x7FF, body_len=256):
    word1 = (nuas << 29) | (sr_code << 24) | (frame_bits << 4) | (lfe << 10)
    return struct.pack(">II", 0x7FFE8001, word1) + bytes(body_len)


class DemuxTests(unittest.TestCase):
    def test_ac3_burst_geometry_confirmed(self):
        words = burst_words(dec.IEC61937_AC3, ac3_payload()) * 2
        geo, reason = dec.probe_geometry(words, confirm_bursts=2)
        self.assertIsNone(reason)
        self.assertEqual((geo["codec"], geo["channels"], geo["layout"],
                          geo["sample_rate"]), ("ac3", 6, "5.1", 48000))

    def test_single_burst_not_confirmed(self):
        geo, reason = dec.probe_geometry(
            burst_words(dec.IEC61937_AC3, ac3_payload()), confirm_bursts=2)
        self.assertIsNone(geo)
        self.assertIn("non confermata", reason)

    def test_dts_burst_geometry(self):
        words = burst_words(dec.IEC61937_DTS1, dts_payload()) * 2
        geo, reason = dec.probe_geometry(words, confirm_bursts=2)
        self.assertIsNone(reason)
        self.assertEqual((geo["codec"], geo["channels"], geo["sample_rate"]),
                         ("dts", 6, 48000))

    def test_pcm_stereo_has_no_bursts(self):
        geo, reason = dec.probe_geometry([100, -100] * 64, confirm_bursts=2)
        self.assertIsNone(reason)
        self.assertEqual((geo["codec"], geo["layout"]), ("pcm", "2.0"))

    def test_unknown_datatype_fail_closed(self):
        info, reason = dec.parse_burst_header(
            [dec.SYNC1, dec.SYNC2, 0x7F, 16] + [0] * 8)
        self.assertIsNone(info)
        self.assertIn("data_type", reason)

    def test_error_flag_fail_closed(self):
        info, reason = dec.parse_burst_header(
            [dec.SYNC1, dec.SYNC2, dec.IEC61937_AC3 | 0x80, 16] + [0] * 8)
        self.assertIsNone(info)
        self.assertIn("error flag", reason)


class RouterTests(unittest.TestCase):
    def test_51_to_22_bass_managed_dual_sub(self):
        block, reason, notes = router.matrix_mc_block("5.1", "2.2", crossover_hz=80.0)
        self.assertIsNone(reason)
        self.assertEqual((block["channels"], block["output_channels"]), (6, 4))
        hi, lo = block["matrix_high"], block["matrix_low"]
        w = 1.0 / math.sqrt(2.0)
        self.assertAlmostEqual(lo[2][0], w)   # FL low band -> sub1
        self.assertAlmostEqual(lo[3][5], w)   # discrete LFE (col 5) -> sub2
        self.assertAlmostEqual(lo[2][5], w)   # discrete LFE -> sub1
        self.assertAlmostEqual(hi[0][2], w)   # centre folded into FL (-3 dB)
        self.assertTrue(any("ripiegato" in n for n in notes))

    def test_51_to_51_identity_with_crossover(self):
        block, reason, _ = router.matrix_mc_block("5.1", "5.1", crossover_hz=100.0)
        self.assertIsNone(reason)
        self.assertEqual(block["output_channels"], 6)
        self.assertEqual(block["matrix_high"][0][0], 1.0)
        self.assertEqual(block["matrix_low"][5][5], 1.0)  # LFE (row/col 5 of 5.1)

    def test_upmix_refused_without_explicit_flag(self):
        block, reason, _ = router.matrix_mc_block("2.0", "5.1")
        self.assertIsNone(block)
        self.assertIn("upmix", reason)

    def test_upmix_explicit_centre_from_fronts(self):
        block, reason, _ = router.matrix_mc_block(
            "2.0", "3.1", upmix=True, crossover_hz=80.0)
        self.assertIsNone(reason)
        hi = block["matrix_high"]
        self.assertEqual((hi[2][0], hi[2][1]), (0.5, 0.5))

    def test_unknown_layout_refused(self):
        block, reason, _ = router.matrix_mc_block("9.1", "5.1")
        self.assertIsNone(block)
        self.assertIn("non supportato", reason)

    def test_bass_management_without_sub_refused(self):
        block, reason, _ = router.matrix_mc_block("5.1", "5.0", crossover_hz=80.0)
        self.assertIsNone(block)
        self.assertIn("sub", reason)


class MatrixContractTests(unittest.TestCase):
    def test_router_block_validates_and_renders(self):
        block, reason, _ = router.matrix_mc_block(
            "5.1", "5.2", crossover_hz=80.0, sample_rate=48000)
        self.assertIsNone(reason)
        norm, reason = mc.validate_mc_block(block)
        self.assertIsNone(reason)
        self.assertEqual((norm["topology"], norm["output_channels"]), ("matrix", 7))
        line = mc.render_mc_config_line(norm)
        self.assertIn("output_channels=7", line)
        self.assertIn("mh0_0=1", line)
        self.assertIn("crossover_hz=80", line)
        self.assertEqual(mc.mc_required_playback_format(norm, 48000)["channels"], 7)

    def test_matrix_coeff_out_of_range_rejected(self):
        hi = [[0.0] * 6 for _ in range(6)]; hi[0][0] = 1.0
        lo = [[0.0] * 6 for _ in range(6)]; lo[0][0] = 99.0
        _, reason = mc.validate_mc_block({
            "channels": 6, "layout": "5.1", "topology": "matrix",
            "output_channels": 6, "matrix_high": hi, "matrix_low": lo})
        self.assertIn("fuori range", reason or "")

    def test_matrix_shape_mismatch_rejected(self):
        _, reason = mc.validate_mc_block({
            "channels": 6, "layout": "5.1", "topology": "matrix",
            "output_channels": 6,
            "matrix_high": [[1.0] * 5 for _ in range(6)],
            "matrix_low": [[0.0] * 6 for _ in range(6)]})
        self.assertIn("colonne", reason or "")

    def test_output_channels_without_matrix_rejected(self):
        _, reason = mc.validate_mc_block({
            "channels": 6, "topology": "identity", "output_channels": 6})
        self.assertIn("solo con topology=matrix", reason or "")

    def test_demux_geometry_drives_router(self):
        words = burst_words(dec.IEC61937_AC3, ac3_payload()) * 2
        geo, _ = dec.probe_geometry(words, confirm_bursts=2)
        block, reason, _ = router.matrix_mc_block(
            geo["layout"], "2.2", crossover_hz=80.0, sample_rate=geo["sample_rate"])
        self.assertIsNone(reason)
        norm, reason = mc.validate_mc_block(block)
        self.assertIsNone(reason)
        self.assertEqual(mc.layout_channels(norm["layout"]), 4)


if __name__ == "__main__":
    unittest.main()

