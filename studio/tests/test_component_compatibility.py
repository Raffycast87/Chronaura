import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from component_manager import component_compatibility

class ComponentCompatibilityTests(unittest.TestCase):
    def setUp(self):
        self.target = {"fingerprint": "vm42-test-fingerprint"}
        self.cpu = {"isa": {"sse2": True, "avx2": False}, "physical_cores": 2}
        self.manifest = {
            "hardware_requirements": {"isa": ["sse2"], "physical_cores": 2,
                                       "ram_bytes": 0, "realtime_benchmark_required": True},
            "target_fingerprint": self.target["fingerprint"],
            "qualification": {"state": "runtime-qualified", "target_fingerprint": self.target["fingerprint"]},
        }
        self.benchmark = {"target_fingerprint": self.target["fingerprint"],
                          "p99_block_ms": 1.0, "dsp_budget_ms": 10.0,
                          "runs": 1000, "xruns": 0}

    def test_isa_mismatch_blocks(self):
        self.manifest["hardware_requirements"]["isa"] = ["sse2", "avx2"]
        r = component_compatibility(self.manifest, self.cpu, 1024, self.benchmark, self.target)
        self.assertFalse(r["compatible"])
        self.assertEqual(r["state"], "incompatible")

    def test_missing_target_blocks(self):
        r = component_compatibility(self.manifest, self.cpu, 1024, self.benchmark, None)
        self.assertFalse(r["runtime_eligible"])
        self.assertIn("Hardware Target non configurato: qualifica locale impossibile", r["blockers"])

    def test_missing_benchmark_blocks(self):
        r = component_compatibility(self.manifest, self.cpu, 1024, None, self.target)
        self.assertFalse(r["runtime_eligible"])
        self.assertEqual(r["state"], "incompatible")

    def test_foreign_target_blocks(self):
        self.manifest["qualification"]["target_fingerprint"] = "other-pc"
        r = component_compatibility(self.manifest, self.cpu, 1024, self.benchmark, self.target)
        self.assertFalse(r["runtime_eligible"])

    def test_local_qualified_component_passes(self):
        r = component_compatibility(self.manifest, self.cpu, 1024, self.benchmark, self.target)
        self.assertTrue(r["runtime_eligible"], r["blockers"])

if __name__ == "__main__":
    unittest.main()
