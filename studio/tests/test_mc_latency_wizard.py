"""MC-ASRC-01 contract: worst-case latency planner + CPU model.

Covers: single 16ch DAC clock-unico plan, multi-DAC follower plan
(worst-case = slowest follower), fail-closed on missing/invalid fields,
over-budget => incompatible (Safety blocker, TST-109 semantics),
no benchmark => needs-verification (never compatible), guardian check
'mc-latency' present only in the MC branch.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mc_latency_wizard import plan_latency, wizard_report, _ms  # noqa: E402

BASE = {"sample_rate": 48000, "channels": 8, "period_frames": 512,
        "buffer_frames": 1024, "ring_frames": 8192, "asrc_taps": 64,
        "latency_budget_ms": 50.0}


def test_single_device_16ch_budget():
    cfg = dict(BASE, channels=16, devices=[
        {"role": "master", "channels": 16, "period_frames": 512,
         "buffer_frames": 1024}])
    p = plan_latency(cfg)
    assert p["state"] == "compatible", p
    assert p["worst_latency_ms"] < 50.0


def test_multi_dac_follower_worst_case():
    cfg = dict(BASE, devices=[
        {"role": "master", "channels": 2, "period_frames": 512, "buffer_frames": 2048},
        {"role": "follower", "channels": 2, "period_frames": 512, "buffer_frames": 8192}])
    p = plan_latency(cfg)
    assert p["per_device_ms"][1]["latency_ms"] > p["per_device_ms"][0]["latency_ms"]
    assert p["worst_latency_ms"] == p["per_device_ms"][1]["latency_ms"]


def test_over_budget_incompatible():
    cfg = dict(BASE, buffer_frames=192000, devices=[
        {"role": "follower", "channels": 2, "period_frames": 512, "buffer_frames": 192000}])
    p = plan_latency(cfg)
    assert p["state"] == "incompatible"
    assert any("budget" in e for e in p["errors"])


def test_fail_closed_missing_fields():
    p = plan_latency({"channels": 6})
    assert p["state"] == "incompatible"
    assert p["errors"]


def test_no_benchmark_needs_verification():
    cfg = dict(BASE, devices=[{"role": "master", "channels": 8,
                               "period_frames": 512, "buffer_frames": 1024}])
    r = wizard_report(cfg, None)
    assert r["overall"] == "needs-verification", r
    assert r["cpu"]["eligible"] is False  # missing evidence never qualifies


def test_component_sum_matches():
    cfg = dict(BASE)
    p = plan_latency(cfg)
    c = p["components_ms"]
    expect = (c["capture_period"] + c["dsp_block"] + c["playback_buffer"]
              + c["asrc_group_delay"] + c["decode_declared"])
    assert abs(p["worst_latency_ms"] - expect) < 0.01


def test_guardian_mc_latency_check_only_mc_branch():
    import hardware_advisor as ha
    stereo = ha.advise({"path_mode": "fir", "output_mode": "pcm"})
    assert all(c["id"] != "mc-latency" for c in stereo["checks"])
    mc = ha.advise({"path_mode": "fir", "output_mode": "pcm",
                    "capture_rate": 48000,
                    "mc": {"channels": 6, "sample_rate": 48000}})
    ids = [c["id"] for c in mc["checks"]]
    assert "mc-latency" in ids
    chk = next(c for c in mc["checks"] if c["id"] == "mc-latency")
    assert chk["state"] in ("compatible", "needs-verification", "incompatible")
