"""Retired Rev E selection test; current coverage lives in Studio's active API."""
import unittest


@unittest.skip("Superseded by studio/tests/test_audio_endpoint_inventory.py and test_api_contracts.py")
class LegacyAudioDeviceSelectionTests(unittest.TestCase):
    def test_retired_web_server_selection_contract(self):
        self.fail("Legacy web/server.py was removed; test the current Studio API instead")
