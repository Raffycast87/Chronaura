from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
WASAPI = (ROOT / "dsp-evolution/src/audio_backend_wasapi.cpp").read_text(encoding="utf-8")
CMAKE = (ROOT / "dsp-evolution/CMakeLists.txt").read_text(encoding="utf-8")


class WindowsBackendSourceContractTests(unittest.TestCase):
    def test_wasapi_is_guarded_to_native_windows_build(self):
        self.assertIn('#if !defined(_WIN32)', WASAPI)
        # WIN-01 (2026-12-12): esclusione formale del target Windows (DEC-10).
        # Il CMake reale vive in dsp-evolution/ ed e un frammento dipendente da un
        # parent non presente nel workspace: nessuna build Windows e dichiarata.
        # La guardia nativa resta nel sorgente WASAPI; il CMake collega avrt solo sotto WIN32.
        self.assertIn("if(WIN32)", CMAKE)
        self.assertIn("avrt", CMAKE)

    def test_shared_event_and_exclusive_push_modes_are_distinct(self):
        self.assertIn('flags |= AUDCLNT_STREAMFLAGS_EVENTCALLBACK', WASAPI)
        self.assertIn('client->SetEventHandle(event_handle)', WASAPI)
        self.assertIn('Exclusive push-mode uses bounded 1 ms polling', WASAPI)
        self.assertIn('duration = frames_to_hns(request.buffer_frames, request.rate)', WASAPI)

    def test_formats_must_match_exactly_without_closest_fallback(self):
        self.assertIn('if (hr != S_OK)', WASAPI)
        self.assertIn('formato WASAPI non supportato esattamente', WASAPI)
        self.assertIn('if (closest) CoTaskMemFree(closest)', WASAPI)

    def test_discontinuity_and_endpoint_invalidation_fail_closed(self):
        self.assertIn('AUDCLNT_BUFFERFLAGS_DATA_DISCONTINUITY', WASAPI)
        self.assertIn('return copied ? static_cast<long>(copied) : -EPIPE', WASAPI)
        self.assertIn('AUDCLNT_E_RESOURCES_INVALIDATED', WASAPI)
        self.assertIn('return -ENODEV', WASAPI)

    def test_capture_packets_are_released_on_error_and_com_is_released_in_apartment(self):
        self.assertIn('capture_->ReleaseBuffer(packet_frames)', WASAPI)
        destructor = WASAPI[WASAPI.index('~WasapiPcmStream()'):WASAPI.index('int prepare()')]
        self.assertLess(destructor.index('capture_.reset()'), destructor.index('if (event_)'))
        self.assertNotIn('ReleaseBuffer(0)', WASAPI)

    def test_clock_domain_is_not_claimed_as_qualified(self):
        self.assertIn('wasapi-exclusive-endpoint-unqualified', WASAPI)
        self.assertIn('windows-audio-engine-shared-unqualified', WASAPI)


if __name__ == "__main__":
    unittest.main()
