"""Health and status controller for the ChronAura Studio Control API v1."""
from __future__ import annotations

from datetime import datetime, timezone

from virtual_audio import DEFAULT_CONFIG as SIM_DEFAULT_CONFIG
from simulation_engine import snapshot as simulation_engine_snapshot
from component_policy import load_target
from cpu_benchmark import current_report as cpu_benchmark_report
from phase5_qualification import snapshot as phase5_snapshot
from strict_json import read_json_file


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def field(value, unit="", source="", state="unavailable", note=None):
    result = {"value": value, "unit": unit, "source": source, "state": state, "timestamp": utc_now()}
    if note:
        result["note"] = note
    return result


def load_json(path, default):
    try:
        return read_json_file(path, max_bytes=8_000_000)
    except Exception:
        return default


class HealthStatusController:
    """Handles all GET endpoints in the health/status family."""

    def __init__(self, state, patchbay_path, patchbay_runtime_path, simulation_path,
                 status_path, staged_path, filter_catalog,
                 simulation_enabled_fn, simulation_state_fn, default_simulation_state_fn,
                 save_simulation_state_fn, capabilities_fn, devices_fn,
                 advisor_fn, safety_fn, profiles_fn, config_fn, analyzer_fn, components_fn,
                 cpu_benchmark_report_fn, phase5_snapshot_fn):
        self._state = state
        self._patchbay_path = patchbay_path
        self._patchbay_runtime_path = patchbay_runtime_path
        self._simulation_path = simulation_path
        self._status_path = status_path
        self._staged_path = staged_path
        self._filter_catalog = filter_catalog
        self._simulation_enabled_fn = simulation_enabled_fn
        self._simulation_state_fn = simulation_state_fn
        self._default_simulation_state_fn = default_simulation_state_fn
        self._save_simulation_state_fn = save_simulation_state_fn
        self._capabilities_fn = capabilities_fn
        self._devices_fn = devices_fn
        self._advisor_fn = advisor_fn
        self._safety_fn = safety_fn
        self._profiles_fn = profiles_fn
        self._config_fn = config_fn
        self._analyzer_fn = analyzer_fn
        self._components_fn = components_fn
        self._cpu_benchmark_report = cpu_benchmark_report_fn
        self._phase5_snapshot = phase5_snapshot_fn

    def handle_get(self, path: str):
        if path == "/api/v1/health":
            return self._health()
        if path == "/api/v1/simulation":
            return self._simulation()
        if path == "/api/v1/simulation/engine":
            return self._simulation_engine()
        if path == "/api/v1/capabilities":
            return self._capabilities()
        if path == "/api/v1/devices":
            return self._devices()
        if path == "/api/v1/status":
            return self._status()
        if path == "/api/v1/telemetry":
            return self._telemetry()
        if path == "/api/v1/config":
            return self._config()
        if path == "/api/v1/profiles":
            return self._profiles()
        if path == "/api/v1/analyzer":
            return self._analyzer()
        if path == "/api/v1/components":
            return self._components()
        if path == "/api/v1/developer/status":
            return self._developer_status()
        if path == "/api/v1/hardware/target":
            return self._hardware_target()
        if path == "/api/v1/advisor":
            return self._advisor()
        if path == "/api/v1/safety":
            return self._safety()
        if path == "/api/v1/benchmark":
            return self._benchmark()
        if path == "/api/v1/phase5":
            return self._phase5()
        return None

    def _health(self):
        return 200, {"ok": True, "version": "2.3.0-rc3", "timestamp": utc_now()}, None

    def _simulation(self):
        sim = self._simulation_state_fn()
        enabled = bool(sim.get("enabled"))
        return 200, {
            "schema": "chronaura-studio-simulation/1",
            "enabled": enabled,
            "mode": "simulation" if enabled else "native",
            "engine_actions_blocked": enabled,
            "device_count": 7 if enabled else None,
            "state_path": str(self._simulation_path),
            "note": "La simulazione usa endpoint fittizi e una configurazione separata; non apre audio e non modifica la configurazione reale.",
        }, None

    def _simulation_engine(self):
        return 200, {**simulation_engine_snapshot(), "enabled": self._simulation_enabled_fn()}, None

    def _capabilities(self):
        return 200, self._capabilities_fn(), None

    def _devices(self):
        return 200, self._devices_fn(), None

    def _status(self):
        return 200, self._state.status(), None

    def _telemetry(self):
        return 200, self._state.telemetry(), None

    def _config(self):
        return 200, self._state.config(), None

    def _profiles(self):
        return 200, self._state.profiles(), None

    def _analyzer(self):
        return 200, self._state.analyzer(), None

    def _components(self):
        return 200, self._state.components(), None

    def _developer_status(self):
        from component_policy import DEVELOPER_TOKEN
        return 200, {
            "developer_mode_available": bool(DEVELOPER_TOKEN),
            "hardware_target": load_target(),
            "policy": "Developer actions require X-ChronAura-Developer-Token; no token is returned by the API.",
        }, None

    def _hardware_target(self):
        target = load_target()
        if target is None:
            return 200, {"configured": False, "state": "needs-target-capture"}, None
        return 200, target, None

    def _advisor(self):
        return 200, self._advisor_fn(), None

    def _safety(self):
        return 200, self._safety_fn(), None

    def _benchmark(self):
        return 200, self._cpu_benchmark_report(), None

    def _phase5(self):
        return 200, self._phase5_snapshot(), None