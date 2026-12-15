#!/usr/bin/env python3
"""Regression tests for read-only ALSA endpoint inventory and staged selection."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
import sys
from unittest.mock import patch

STUDIO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STUDIO))

import audio_devices
import server


class AudioEndpointInventoryTests(unittest.TestCase):
    def test_inventory_preserves_direction_and_stable_alsa_id(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            proc = root / "asound"
            proc.mkdir()
            (proc / "cards").write_text(
                " 0 [HD              ]: USB-Audio - Sound Blaster X-Fi HD\n"
                " 1 [E30             ]: USB-Audio - Topping E30\n",
                encoding="utf-8",
            )
            (proc / "pcm").write_text(
                "00-00: X-Fi optical capture : capture 1\n"
                "01-00: E30 USB playback : playback 1\n"
                "01-01: E30 auxiliary capture : capture 1\n",
                encoding="utf-8",
            )
            with patch("audio_devices.platform.system", return_value="Linux"):
                inventory = audio_devices.enumerate_devices(
                    proc_root=proc, sys_class_sound=root / "missing-sys-class-sound")
            self.assertFalse(inventory["pcm_opened"])
            endpoints = {ep["id"]: ep for card in inventory["cards"] for ep in card["endpoints"]}
            self.assertEqual(endpoints["hw:CARD=HD,DEV=0"]["directions"], ["capture"])
            self.assertEqual(endpoints["hw:CARD=E30,DEV=0"]["directions"], ["playback"])
            self.assertEqual(endpoints["hw:CARD=E30,DEV=1"]["directions"], ["capture"])

    def test_inventory_reports_unavailable_sources_instead_of_false_empty_scan(self):
        with tempfile.TemporaryDirectory() as td:
            missing = Path(td) / "no-asound"
            with patch("audio_devices.platform.system", return_value="Linux"):
                inventory = audio_devices.enumerate_devices(
                    proc_root=missing, sys_class_sound=Path(td) / "missing-sys")
            self.assertEqual(inventory["scan_status"], "unavailable")
            self.assertFalse(inventory["cards_available"])
            self.assertFalse(inventory["pcm_inventory_available"])
            self.assertEqual(len(inventory["inventory_errors"]), 2)

    def test_inventory_reports_partial_sources(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            proc = root / "asound"
            proc.mkdir()
            (proc / "cards").write_text(" 0 [HD ]: USB-Audio - Sound Blaster X-Fi HD\n", encoding="utf-8")
            with patch("audio_devices.platform.system", return_value="Linux"):
                inventory = audio_devices.enumerate_devices(
                    proc_root=proc, sys_class_sound=root / "missing-sys")
            self.assertEqual(inventory["scan_status"], "partial")
            self.assertTrue(inventory["cards_available"])
            self.assertFalse(inventory["pcm_inventory_available"])

    def test_endpoint_resolution_is_direction_specific_and_current(self):
        # Isolate from the host's real Sandbox state (simulation enabled would route to sim: IDs only).
        with patch("server.simulation_state", return_value={"enabled": False}), patch(
            "server.platform.system", return_value="Linux"), patch("audio_devices.platform.system", return_value="Linux"), patch(
            "audio_devices.enumerate_devices"
        ) as enumerate_devices:
            enumerate_devices.return_value = {
                "cards": [
                    {"id": "HD", "endpoints": [
                        {"id": "hw:CARD=HD,DEV=0", "device_index": 0,
                         "directions": ["capture"]},
                    ]},
                    {"id": "E30", "endpoints": [
                        {"id": "hw:CARD=E30,DEV=0", "device_index": 0,
                         "directions": ["playback"]},
                    ]},
                ]
            }
            self.assertEqual(server.resolve_audio_endpoint("hw:CARD=HD,DEV=0", "capture"), ("HD", 0))
            self.assertIsNone(server.resolve_audio_endpoint("hw:CARD=HD,DEV=0", "playback"))
            self.assertEqual(server.resolve_audio_endpoint("hw:CARD=E30,DEV=0", "playback"), ("E30", 0))
            self.assertIsNone(server.resolve_audio_endpoint("hw:CARD=REMOVED,DEV=0", "playback"))
            self.assertIsNone(server.resolve_audio_endpoint("../runtime.conf", "capture"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
