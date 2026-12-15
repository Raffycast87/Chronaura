"""TST-109 Contract Guardian: required ALSA format vs probed device facts.

Mirrors chronaura.cpp:1124-1137/1206-1207 — capture always S16_LE;
Direct PCM playback S32_LE @fs_in (16 valid bits, TST-110); DSD256/DoP
S32_LE @705600; FIR PCM container
from pcm_container_bits @ fs_in*oversampling. Probe evidence is read-only
procfs (/proc/asound/<card>/stream*); a probed incompatibility must block
in Safety before any Engine STOP, unknown evidence must stay
needs-verification (never inferred from device names).
"""
import os, sys, unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import hardware_advisor as ha

E30_STREAM = """MiniDSP E30 at usb-0000:00:14.0-2, high speed : USB Audio

Playback:
  Status: Stop
  Interface 1
    Altset 1
      Format: S32_LE
      Channels: 2
      Endpoint: 1 OUT (ASYNC)
      Rates: 44100, 48000, 88200, 96000, 176400, 192000, 352800
    Altset 2
      Format: DSD_U32_BE
      Channels: 2
      Endpoint: 1 OUT (ASYNC)
      Rates: 352800, 705600
"""

CARDS = " 2 [E30              ]: USB-Audio - MiniDSP E30\n                      MiniDSP E30 at usb-0000:00:14.0-2, high speed\n 5 [HD               ]: USB-Audio - Sound Blaster X-Fi HD\n                      Sound Blaster X-Fi HD at usb-0000:00:14.0-4, high speed\n"


class RequiredFormatMapTests(unittest.TestCase):
    def test_direct_pcm_requires_s16_at_capture_rate(self):
        # TST-110: Direct PCM playback is S32_LE (16 valid bits) @ fs_in.
        cfg = {'path_mode': 'direct', 'output_mode': 'pcm', 'capture_rate': 44100}
        self.assertEqual(ha.required_playback_format(cfg),
                         {'format': 'S32_LE', 'rate_hz': 44100, 'kind': 'direct-pcm'})

    def test_direct_dsd_and_fir_dsd_require_s32_dop(self):
        for cfg in ({'path_mode': 'direct', 'output_mode': 'dsd256', 'capture_rate': 44100},
                    {'path_mode': 'dsd', 'output_mode': 'dsd256', 'capture_rate': 44100}):
            r = ha.required_playback_format(cfg)
            self.assertEqual((r['format'], r['rate_hz'], r['kind']),
                             ('S32_LE', 705600, 'dop256'))

    def test_fir_pcm_container_mapping_and_rate(self):
        base = {'path_mode': 'fir', 'output_mode': 'pcm', 'capture_rate': 44100,
                'oversampling': 8}
        self.assertEqual(ha.required_playback_format({**base, 'pcm_container_bits': 16})['format'], 'S16_LE')
        self.assertEqual(ha.required_playback_format({**base, 'pcm_container_bits': 24})['format'], 'S24_3LE')
        r = ha.required_playback_format({**base, 'pcm_container_bits': 32})
        self.assertEqual((r['format'], r['rate_hz']), ('S32_LE', 352800))

    def test_capture_always_s16(self):
        self.assertEqual(ha.required_capture_format({'capture_rate': 88200}),
                         {'format': 'S16_LE', 'rate_hz': 88200, 'kind': 'capture'})


class GuardianCheckTests(unittest.TestCase):
    def _probed_e30(self):
        return ha._parse_stream_capabilities(E30_STREAM)

    def test_parse_unions_all_altsets(self):
        caps = self._probed_e30()
        self.assertIn('S32_LE', caps['formats'])
        self.assertIn('DSD_U32_BE', caps['formats'])
        self.assertIn(705600, caps['rates'])
        self.assertIn(44100, caps['rates'])

    def test_direct_pcm_on_s32_only_dac_is_compatible(self):
        # TST-110: E30 accepts S32_LE/DSD_U32_BE only; Direct PCM now asks
        # S32_LE (16 valid bits) so it is compatible by probe evidence.
        req = ha.required_playback_format(
            {'path_mode': 'direct', 'output_mode': 'pcm', 'capture_rate': 44100})
        check = ha._format_guardian_check('playback-format', req, self._probed_e30(), 'Playback')
        self.assertEqual(check['state'], 'compatible', check)

    def test_direct_pcm_on_s16_only_dac_is_incompatible(self):
        # Inverse of TST-108: an S16-only DAC cannot take the S32_LE Direct
        # PCM transport; the Guardian must block with probe evidence.
        req = ha.required_playback_format(
            {'path_mode': 'direct', 'output_mode': 'pcm', 'capture_rate': 44100})
        probed = {'formats': {'S16_LE'}, 'rates': {44100}, 'source': '/proc/asound/card9/stream0'}
        check = ha._format_guardian_check('playback-format', req, probed, 'Playback')
        self.assertEqual(check['state'], 'incompatible')
        self.assertIn('S32_LE', check['detail'])

    def test_fir_pcm_and_dsd_on_e30_are_compatible(self):
        for cfg in ({'path_mode': 'fir', 'output_mode': 'pcm', 'capture_rate': 44100,
                     'oversampling': 8, 'pcm_container_bits': 32},
                    {'path_mode': 'direct', 'output_mode': 'dsd256', 'capture_rate': 44100}):
            req = ha.required_playback_format(cfg)
            check = ha._format_guardian_check('playback-format', req, self._probed_e30(), 'Playback')
            self.assertEqual(check['state'], 'compatible', check)

    def test_rate_missing_from_probe_is_incompatible(self):
        req = {'format': 'S32_LE', 'rate_hz': 768000, 'kind': 'fir-pcm'}
        check = ha._format_guardian_check('playback-format', req, self._probed_e30(), 'Playback')
        self.assertEqual(check['state'], 'incompatible')

    def test_unknown_probe_is_needs_verification_not_compatible(self):
        req = ha.required_playback_format(
            {'path_mode': 'direct', 'output_mode': 'pcm', 'capture_rate': 44100})
        for probed in (None, {'formats': set(), 'rates': set()}):
            check = ha._format_guardian_check('playback-format', req, probed, 'Playback')
            self.assertEqual(check['state'], 'needs-verification')

class SafetyBlockerTests(unittest.TestCase):
    def test_safety_blockers_include_incompatible_playback_format(self):
        # advice built with a real incompatible Guardian check; safety_report
        # must promote it to a blocker (Engine never STOPped on Apply).
        cfg = {'path_mode': 'direct', 'output_mode': 'pcm', 'capture_rate': 44100}
        probe = {'formats': {'S16_LE'}, 'rates': {44100}, 'source': '/proc/asound/card9/stream0'}
        req = ha.required_playback_format(cfg)
        advice = {'cpu_budget': {'eligible': True, 'start_allowed': True,
                                 'qualified': True, 'reason': None},
                  'host': {'isa': {'sse2': True}}, 'overall': 'incompatible',
                  'checks': [ha._format_guardian_check(
                      'playback-format', req, probe, 'Playback')]}
        with patch.object(ha, 'advise', return_value=advice), \
             patch.object(ha.platform, 'system', return_value='Linux'):
            report = ha.safety_report(cfg)
        self.assertFalse(report['can_start'])
        self.assertTrue(any('S32_LE' in b for b in report['blockers']),
                        report['blockers'])



if __name__ == '__main__':
    unittest.main()

