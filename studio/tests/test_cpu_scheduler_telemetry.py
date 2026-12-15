"""Focused tests for measured CPU scheduler telemetry parsing and deltas."""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

STUDIO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STUDIO_ROOT))

import server


def test_cpu_core_counters_ignore_guest_time_and_malformed_lines():
    counters = server.parse_cpu_core_counters(
        "cpu0 100 0 0 20 0 0 0 0 50 50\n"
        "cpu1 20 0 broken 10\n"
        "cpu-total 400 0 0 100\n"
    )
    assert counters == {0: (120, 20)}


def test_host_cpu_counter_total_excludes_guest_counters():
    raw = "cpu 100 0 0 20 0 0 0 0 50 50\n"
    with patch.object(server, "read_text", return_value=raw):
        assert server.read_cpu_counters() == (120, 20)


def test_core_utilization_uses_counter_delta_and_omits_new_or_reset_cores():
    samples = server.cpu_core_utilization(
        {0: (100, 50), 1: (200, 90)},
        {0: (120, 55), 2: (40, 10)},
        1.0,
    )
    assert samples == [{"cpu_id": 0, "utilization_pct": 75.0, "state": "measured"}]
    assert server.cpu_core_utilization({0: (100, 50)}, {0: (90, 45)}, 1.0) == []


def test_thread_stat_parser_handles_parentheses_in_command_name():
    suffix = ["R"] + ["0"] * 10 + ["11", "7"]
    assert server.parse_thread_cpu_ticks(f"42 (worker ) with ) chars) {' '.join(suffix)}") == 18
    assert server.parse_thread_cpu_ticks("malformed stat") is None


def test_thread_counter_reader_uses_only_engine_published_thread_ids():
    suffix = ["R"] + ["0"] * 10 + ["11", "7"]
    status = {
        "engine": {"pid": 42},
        "startup": {"thread_placement": {
            "capture": {"thread_id": 321},
            "dsp": {"thread_id": 0},
        }},
    }
    with patch.object(server.platform, "system", return_value="Linux"), patch.object(
        server, "read_text", return_value=f"321 (capture) {' '.join(suffix)}"
    ) as read:
        assert server.read_engine_thread_counters(status) == {"capture": (321, 18)}
    read.assert_called_once_with(Path("/proc/42/task/321/stat"))


def test_thread_utilization_requires_same_thread_and_uses_one_core_scale():
    previous = {"dsp": (321, 100), "capture": (123, 80)}
    current = {"dsp": (321, 125), "capture": (124, 95)}
    with patch.object(server.os, "sysconf", return_value=100, create=True):
        samples = server.engine_thread_utilization(previous, current, 1.0)
    assert samples == [{"role": "dsp", "thread_id": 321,
                        "utilization_pct": 25.0, "state": "measured"}]
