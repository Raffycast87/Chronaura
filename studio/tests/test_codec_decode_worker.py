"""MC-DEC-02: non-realtime decode worker (synthetic decoder, no ffmpeg).

Covers: compressed essence -> PCM via injected decoder; no backend ->
fail-closed blocked (never invented PCM); PCM essence passthrough;
inconclusive probe passthrough; bounded ring drop-newest semantics;
decoded PCM geometry drives mc_router 5.1->2.2 validated block.
No ALSA, no ffmpeg subprocess, no hardware.
"""
import os
import struct
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import codec_decode_worker as dw
import codec_demux as dec
import mc_router as router
import multichannel as mc


def burst_words(data_type, payload):
    pd = len(payload) * 8 if data_type in (dec.IEC61937_AC3, dec.IEC61937_EAC3) else len(payload)
    words = [dec.SYNC1, dec.SYNC2, data_type, pd]
    padded = payload + (b"\x00" if len(payload) % 2 else b"")
    return words + list(struct.unpack("<%dH" % (len(padded) // 2), padded))


def ac3_payload(acmod=7, lfe=1, fscod=0, frmsizecod=18, body_len=800):
    b4 = (fscod << 6) | (frmsizecod & 0x3F)
    b6 = (acmod << 5) | (lfe << 4)
    head = struct.pack(">HHBB B", dec.AC3_SYNCWORD, 0, b4, 0x40, b6)
    return head + bytes(body_len)


def fake_decoder(payloads, geometry):
    """Synthetic 5.1 decoder: 1536 frames/ch of constant per-channel tones."""
    ch = geometry["channels"]
    frames = 1536
    samples = []
    for f in range(frames):
        for c in range(ch):
            samples.append((c + 1) * 0.01)
    return struct.pack("<%df" % len(samples), *samples), None


class DecodeWordsTests(unittest.TestCase):
    def test_compressed_with_decoder_returns_pcm(self):
        words = burst_words(dec.IEC61937_AC3, ac3_payload()) * 2
        pcm, geo, reason = dw.decode_words(words, decoder=fake_decoder)
        self.assertIsNone(reason)
        self.assertEqual((geo["codec"], geo["layout"]), ("ac3", "5.1"))
        self.assertEqual(dw.pcm_frame_count(pcm, geo["channels"]), 1536)
        vals = dw.pcm_words_f32(pcm)
        self.assertAlmostEqual(vals[0], 0.01)  # FL frame 0
        self.assertAlmostEqual(vals[5], 0.06)  # LFE frame 0

    def test_compressed_without_backend_blocked(self):
        words = burst_words(dec.IEC61937_AC3, ac3_payload()) * 2
        pcm, geo, reason = dw.decode_words(words, decoder=None, ffmpeg_path="/nonexistent/ffmpeg")
        self.assertIsNone(pcm)
        self.assertEqual(geo["codec"], "ac3")
        self.assertIn("non disponibile", reason)
        self.assertIn("inventata", reason)

    def test_decoder_failure_fail_closed(self):
        words = burst_words(dec.IEC61937_AC3, ac3_payload()) * 2
        pcm, geo, reason = dw.decode_words(
            words, decoder=lambda p, g: (None, "boom sintetica"))
        self.assertIsNone(pcm)
        self.assertIn("boom", reason)

    def test_pcm_essence_passthrough(self):
        pcm, geo, reason = dw.decode_words([100, -100] * 64, decoder=fake_decoder)
        self.assertIsNone(pcm)
        self.assertIsNone(reason)
        self.assertEqual(geo["codec"], "pcm")

    def test_unconfirmed_burst_passthrough(self):
        words = burst_words(dec.IEC61937_AC3, ac3_payload())
        pcm, geo, reason = dw.decode_words(words, decoder=fake_decoder)
        self.assertIsNone(pcm)
        self.assertIsNone(geo)
        self.assertIn("non confermata", reason)


class RingTests(unittest.TestCase):
    def test_ring_roundtrip_and_overflow_drop_newest(self):
        ring = dw.DecodeRing(capacity_bytes=16)
        self.assertTrue(ring.write(b"0123456789"))
        self.assertFalse(ring.write(b"0123456789ABCDEF"))  # does not fit
        self.assertEqual(ring.dropped_blocks, 1)
        self.assertEqual(ring.read(4), b"0123")
        self.assertEqual(ring.available(), 6)
        self.assertTrue(ring.write(b"XYZ"))
        self.assertEqual(ring.read(9), b"456789XYZ")


class BedOnlyTests(unittest.TestCase):
    """TST-110 Phase A: bed-only decode of already-demuxed essence."""

    GEO = {"codec": "truehd", "channels": 8, "layout": None, "sample_rate": 48000}

    def test_bed_only_success_declares_objects_absent(self):
        kind, pcm, geo, reason = dw.decode_bed_essence(
            [b"payload"], dict(self.GEO), decoder=lambda p, g: (struct.pack("<8f", *([0.1] * 8)), None))
        self.assertEqual(kind, "bed_only")
        self.assertTrue(geo["bed_only"])
        self.assertEqual(geo["objects"], "absent")
        self.assertEqual(geo["layout"], "7.1")
        self.assertIn("oggetti assenti", reason)

    def test_bed_over_spdif_refused_before_decoder(self):
        called = []
        kind, pcm, geo, reason = dw.decode_bed_essence(
            [b"x"], dict(self.GEO), transport="spdif",
            decoder=lambda p, g: called.append(p) or (b"\x00" * 32, None))
        self.assertEqual(kind, "blocked")
        self.assertIsNone(pcm)
        self.assertEqual(called, [])
        self.assertIn("S/PDIF", reason)

    def test_bed_non_bed_codec_refused(self):
        geo = {"codec": "ac3", "channels": 6, "layout": "5.1", "sample_rate": 48000}
        kind, pcm, _, reason = dw.decode_bed_essence([b"x"], geo, decoder=fake_decoder)
        self.assertEqual(kind, "blocked")
        self.assertIn("non-bed", reason)

    def test_bed_geometry_fail_closed(self):
        bad = dict(self.GEO, channels=12)
        kind, pcm, _, reason = dw.decode_bed_essence([b"x"], bad, decoder=fake_decoder)
        self.assertEqual(kind, "blocked")
        self.assertIn("fuori range", reason)
        bad2 = dict(self.GEO, sample_rate=22050)
        kind, pcm, _, reason = dw.decode_bed_essence([b"x"], bad2, decoder=fake_decoder)
        self.assertEqual(kind, "blocked")
        self.assertIn("non ammesso", reason)

    def test_bed_no_backend_blocked(self):
        kind, pcm, geo, reason = dw.decode_bed_essence(
            [b"x"], dict(self.GEO), ffmpeg_path="/nonexistent/ffmpeg")
        self.assertEqual(kind, "blocked")
        self.assertIn("assente", reason)
        self.assertIn("inventata", reason)

    def test_bed_decoder_failure_fail_closed(self):
        kind, pcm, geo, reason = dw.decode_bed_essence(
            [b"x"], dict(self.GEO), decoder=lambda p, g: (None, "boom bed"))
        self.assertEqual(kind, "blocked")
        self.assertIn("boom", reason)


class PipelineTests(unittest.TestCase):
    def test_decoded_geometry_drives_51_to_22_matrix(self):
        words = burst_words(dec.IEC61937_AC3, ac3_payload()) * 2
        pcm, geo, reason = dw.decode_words(words, decoder=fake_decoder)
        self.assertIsNone(reason)
        ring = dw.DecodeRing()
        self.assertTrue(ring.write(pcm))
        block, reason, _ = router.matrix_mc_block(
            geo["layout"], "2.2", crossover_hz=80.0,
            sample_rate=geo["sample_rate"])
        self.assertIsNone(reason)
        norm, reason = mc.validate_mc_block(block)
        self.assertIsNone(reason)
        self.assertEqual((norm["channels"], norm["output_channels"]), (6, 4))


if __name__ == "__main__":
    unittest.main()
