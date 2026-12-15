#!/usr/bin/env python3
"""Windows WASAPI MMDevice inventory and staging contract tests (no audio opened)."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

STUDIO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STUDIO))

import audio_devices
import server


class WindowsWasapiInventoryTests(unittest.TestCase):
    def setUp(self):
        audio_devices._WASAPI_CACHE = None
        audio_devices._WASAPI_CACHE_AT = 0.0
        # Isolate from the host's real Sandbox state (simulation enabled would route to sim: IDs only).
        sim_patch = patch("server.simulation_state", return_value={"enabled": False})
        sim_patch.start()
        self.addCleanup(sim_patch.stop)

    def test_native_probe_maps_stable_ids_and_direction(self):
        payload = {
            "schema": "chronaura-wasapi-endpoints/1",
            "pcm_opened": False,
            "capture": [{"id": "{CAPTURE-ENDPOINT-ID}", "name": "Sound Blaster X-Fi HD", "is_default": True}],
            "playback": [{"id": "{PLAYBACK-ENDPOINT-ID}", "name": "Topping E30", "is_default": True}],
        }
        cards = audio_devices._windows_inventory_from_probe(
            payload,
            config={"capture_match": "{CAPTURE-ENDPOINT-ID}"},
            runtime={"playback": {"device": "{PLAYBACK-ENDPOINT-ID}", "open": True}},
        )
        self.assertEqual(len(cards), 2)
        self.assertEqual(cards[0]["id"], "{CAPTURE-ENDPOINT-ID}")
        self.assertTrue(cards[0]["endpoints"][0]["selectable"])
        self.assertEqual(cards[0]["endpoints"][0]["directions"], ["capture"])
        self.assertTrue(cards[0]["endpoints"][0]["configured_capture"])
        self.assertEqual(cards[1]["endpoints"][0]["directions"], ["playback"])
        self.assertTrue(cards[1]["endpoints"][0]["runtime_playback_open"])
        self.assertNotEqual(cards[0]["identity"], cards[1]["identity"])

    @patch("audio_devices.enumerate_devices")
    @patch("audio_devices.platform.system", return_value="Windows")
    @patch("server.platform.system", return_value="Windows")
    def test_only_native_mmdevice_ids_can_be_staged(self, _platform, _audio_platform, inventory):
        inventory.return_value = {"cards": [
            {"id": "{MMDEVICE-ID}", "inventory_kind": "wasapi", "endpoints": [
                {"id": "{MMDEVICE-ID}", "device_index": 0, "directions": ["capture"]}]},
            {"id": "portaudio:0:4", "inventory_kind": "portaudio-fallback", "endpoints": [
                {"id": "portaudio:0:4", "device_index": 4, "directions": ["capture"]}]},
        ]}
        self.assertEqual(server.resolve_audio_endpoint("{MMDEVICE-ID}", "capture"), ("{MMDEVICE-ID}", 0))
        self.assertIsNone(server.resolve_audio_endpoint("portaudio:0:4", "capture"))
        self.assertIsNone(server.resolve_audio_endpoint("{MMDEVICE-ID}", "playback"))

    @patch("audio_devices.enumerate_devices")
    @patch("audio_devices.platform.system", return_value="Windows")
    @patch("server.platform.system", return_value="Windows")
    def test_portaudio_fallback_resolution_when_no_native_probe(self, _platform, _audio_platform, inventory):
        inventory.return_value = {"cards": [
            {"id": "portaudio:0:4", "inventory_kind": "portaudio-fallback", "endpoints": [
                {"id": "portaudio:0:4", "device_index": 4, "directions": ["capture"]}]},
        ]}
        self.assertEqual(server.resolve_audio_endpoint("portaudio:0:4", "capture"), ("portaudio:0:4", 4))
        self.assertIsNone(server.resolve_audio_endpoint("portaudio:0:4", "playback"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
