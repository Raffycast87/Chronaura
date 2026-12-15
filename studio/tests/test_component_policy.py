import hashlib, os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from component_policy import (fingerprint, validate_qualification_report, REPORT_SCHEMA,
                              REQUIRED_CHECKS, developer_authorized)

class ComponentPolicyTests(unittest.TestCase):
    def setUp(self):
        self.target = {"schema":"chronaura-hardware-target/1", "cpu":{"model":"Intel Celeron 2957U",
            "architecture":"x86_64", "isa":{"sse2":True}, "physical_cores":2, "logical_cpus":2},
            "memory_total_bytes": 4*1024**3, "audio":{"alsa_cards_present":True}}
        self.target["fingerprint"] = fingerprint(self.target)
        self.digest = hashlib.sha256(b"artifact").hexdigest()

    def report(self):
        return {"schema":REPORT_SCHEMA, "target_fingerprint":self.target["fingerprint"],
            "component_sha256":self.digest, "hardware_run":True,
            "checks":{k:"pass" for k in REQUIRED_CHECKS},
            "benchmark":{"p99_block_ms":1.0,"dsp_budget_ms":10.0,"runs":1000,"xruns":0,
                          "target_fingerprint":self.target["fingerprint"]},
            "audio_chain":{"verified":True,"capture_device":"X-Fi HD optical","playback_device":"Topping E30 USB",
                           "capture_format":"S16_LE","playback_format":"S32_LE","sample_rate":44100,"output_mode":"pcm"},
            "engine_build_id":"test-build", "test_suite_sha256":"a"*64}

    def test_complete_report_passes(self):
        r=validate_qualification_report(self.report(),self.digest,self.target)
        self.assertTrue(r["eligible"],r["blockers"])
        self.assertEqual(r["state"],"runtime-qualified")

    def test_foreign_machine_report_rejected(self):
        report=self.report(); report["target_fingerprint"]="different-host"
        r=validate_qualification_report(report,self.digest,self.target)
        self.assertFalse(r["eligible"])

    def test_missing_any_mandatory_test_rejected(self):
        report=self.report(); report["checks"].pop("xrun_recovery")
        r=validate_qualification_report(report,self.digest,self.target)
        self.assertFalse(r["eligible"])

    def test_nonzero_xruns_rejected(self):
        report=self.report(); report["benchmark"]["xruns"]=1
        r=validate_qualification_report(report,self.digest,self.target)
        self.assertFalse(r["eligible"])

    def test_report_for_different_artifact_rejected(self):
        r=validate_qualification_report(self.report(),"b"*64,self.target)
        self.assertFalse(r["eligible"])

    def test_no_token_means_developer_mode_closed(self):
        self.assertFalse(developer_authorized("anything"))

if __name__ == "__main__": unittest.main()
