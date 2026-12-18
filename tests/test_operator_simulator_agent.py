"""Behavioral unit tests for the offline QA-OP-01 simulator.

These tests exercise only the deterministic in-memory harness; they do not
start ChronAura, Engine, ALSA, browsers, or physical audio devices.
"""
from operator_simulator_agent import ENV_SANDBOX_VIRTUAL, OperatorSimulator


def test_simulator_is_virtual_and_engine_stays_offline():
    sim = OperatorSimulator()
    assert sim.state.environment == ENV_SANDBOX_VIRTUAL
    assert sim.api_get("/status") == {"engine": "OFFLINE", "simulation": True}


def test_autoscan_uses_mock_listener_and_mapper():
    sim = OperatorSimulator()
    result = sim.setInputStream({"source": "HDMI", "channels": 8})
    assert result["detected"] is True
    assert sim.api_get("/mc-listener")["inputStream"]["channels"] == 8


def test_one_to_one_assignment_fails_closed_at_declared_capacity():
    sim = OperatorSimulator()
    sim.setInputStream({"source": "HDMI", "channels": 8})
    sim.set_playback("mock-hdmi")
    assert sim.assign_all() is True
    assert len(sim.state.assignments) == 8

    sim.reset()
    sim.setInputStream({"source": "HDMI", "channels": 8})
    sim.set_playback("mock-stereo")
    assert sim.assign_all() is False
    assert sim.state.assignments == {}


def test_distributed_assignment_uses_only_three_declared_stereo_dacs():
    sim = OperatorSimulator()
    sim.setInputStream({"source": "HDMI", "channels": 6})
    assert sim.assign_distributed() is True
    assert set(sim.state.assignments.values()) <= {"mock-dac1", "mock-dac2", "mock-dac3"}
    assert len(sim.state.assignments) == 6

    sim.reset()
    sim.setInputStream({"source": "HDMI", "channels": 7})
    assert sim.assign_distributed() is False
    assert sim.state.assignments == {}


def test_journeys_j1_to_j6_never_claim_real_engine_runtime():
    sim = OperatorSimulator()
    results = [sim.run_journey(i) for i in range(1, 7)]
    assert [r["journey"] for r in results] == [f"J{i}" for i in range(1, 7)]
    assert all(r["environment"] == ENV_SANDBOX_VIRTUAL for r in results)
    assert all(r["engine"] == "OFFLINE" for r in results)
    # J6 is the expected fail-closed case: the declared stereo endpoint cannot
    # satisfy the requested multichannel capacity and no route is applied.
    assert results[5]["assignments"] == {}
    assert results[5]["applied"] is False


def test_scenario_suite_contains_u14_to_u25_and_preserves_offline_state():
    sim = OperatorSimulator()
    results = sim.run_required_scenarios()
    ids = {item["id"] for item in results}
    assert {"U14", "U15", "U16", "U17", "U18", "U21", "U22", "U23", "U24", "U25"} <= ids
    assert all(item["ok"] for item in results)
    assert sim.state.engine_state == "OFFLINE"
    assert sim.state.environment == ENV_SANDBOX_VIRTUAL


def test_u21_cpu_scheduler_is_blocked_in_sandbox():
    sim = OperatorSimulator()
    result = sim.apply_cpu_scheduler("performance")
    assert result["ok"] is False
    assert sim.state.cpu_scheduler_applied is False
    assert sim.state.engine_state == "OFFLINE"


def test_u22_panic_is_readable_and_never_starts_engine():
    sim = OperatorSimulator()
    result = sim.panic()
    assert result["ok"] is True
    assert "Arresto di sicurezza simulato" in result["message"]
    assert result["engine"] == "OFFLINE"


def test_u23_reload_preserves_staged_model_without_claiming_runtime():
    sim = OperatorSimulator()
    sim.setInputStream({"source": "HDMI", "channels": 8})
    sim.set_playback("mock-hdmi")
    assert sim.assign_all() is True
    before = dict(sim.state.assignments)
    result = sim.reload()
    assert result["staged"] is True
    assert result["assignments"] == before
    assert sim.state.reload_count == 1
    assert sim.state.engine_state == "OFFLINE"


def test_u24_fault_api_is_deterministic_and_local():
    sim = OperatorSimulator()
    result = sim.trigger_api_fault()
    assert result["ok"] is False
    assert result["status"] == 503
    assert result["error"] == "mock fault _mc_fault"


def test_u25_guided_wizard_is_multichannel_only():
    sim = OperatorSimulator()
    assert sim.set_mc_wizard_mode("guided") is False
    sim.set_mode("multichannel")
    assert sim.set_mc_wizard_mode("guided") is True
    assert sim.mc_wizard_next() is True
    assert sim.state.wizard_step == 1
    assert sim.state.engine_state == "OFFLINE"
