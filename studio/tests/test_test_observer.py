from __future__ import annotations

from datetime import datetime, timedelta, timezone
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_observer import (
    TestObserverError as _TestObserverError,
    finish_run,
    _mark_stale,
    observer_snapshot,
    record_output_line,
    start_run,
)


class TestObserverTests(unittest.TestCase):
    def test_cpu_scheduler_is_catalogued_without_claiming_a_run(self):
        with tempfile.TemporaryDirectory(prefix="chronaura-test-observer-") as directory:
            with patch.dict(os.environ, {"CHRONAURA_TEST_OBSERVER_DIR": directory}):
                snapshot = observer_snapshot()
                row = next(item for item in snapshot["catalog"] if item["id"] == "cpu-scheduler-policy")
                self.assertEqual(row["reported_status"], "NOT_RUN")
                self.assertIn("non è qualifica hardware", row["scope"])

    def test_records_safe_progress_and_final_result(self):
        with tempfile.TemporaryDirectory(prefix="chronaura-test-observer-") as directory:
            with patch.dict(os.environ, {"CHRONAURA_TEST_OBSERVER_DIR": directory}):
                report = start_run("vdl-tests")
                self.assertEqual(report["state"], "RUNNING")
                self.assertTrue(record_output_line(report, "== Virtual DAC Lab ==\n"))
                self.assertTrue(
                    record_output_line(
                        report,
                        "test_manifest (test_manifest.ManifestTests.test_manifest) ... ok\n",
                    )
                )
                self.assertTrue(record_output_line(report, "Ran 1 test in 0.01s\n"))
                self.assertFalse(record_output_line(report, "private output must not be stored\n"))
                finish_run(report, 0)

                snapshot = observer_snapshot()
                self.assertEqual(snapshot["active_runs"], [])
                run = snapshot["recent_runs"][0]
                self.assertEqual(run["state"], "PASS")
                self.assertEqual(run["progress"]["phase_total"], 1)
                self.assertEqual(run["progress"]["passed_total"], 1)
                self.assertEqual(run["progress"]["current_phase"], "Virtual DAC Lab")
                self.assertEqual(run["summary"], "1 superati, 0 falliti, 0 saltati")
                stored = next((Path(directory) / "runs").glob("*.json")).read_text(encoding="utf-8")
                self.assertNotIn("private output", stored)
                self.assertIn("evidence_date", snapshot)

    def test_rejects_unknown_test_id(self):
        with self.assertRaises(_TestObserverError):
            start_run("not-in-catalog")

    def test_invalid_run_report_is_reported_to_viewer(self):
        with tempfile.TemporaryDirectory(prefix="chronaura-test-observer-") as directory:
            with patch.dict(os.environ, {"CHRONAURA_TEST_OBSERVER_DIR": directory}):
                run_dir = Path(directory) / "runs"
                run_dir.mkdir()
                (run_dir / "broken.json").write_text("{", encoding="utf-8")
                snapshot = observer_snapshot()
                self.assertEqual(len(snapshot["issues"]), 1)
                self.assertEqual(snapshot["recent_runs"], [])

    def test_stale_running_report_is_not_shown_as_live(self):
        run = {
            "state": "RUNNING",
            "updated_at": (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(),
            "summary": None,
        }
        self.assertEqual(_mark_stale(run)["state"], "STALE")


if __name__ == "__main__":
    unittest.main()
