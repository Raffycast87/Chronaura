#!/usr/bin/env python3
"""ChronAura Studio 2.3 local Control API (read-only runtime + staged config).

The HTTP server is the control plane only. It does not run inside an audio callback,
never starts/stops the engine, and never applies changes to the live DSP runtime.
"""
from __future__ import annotations

import json
import os
import shutil
import base64
import binascii
import stat
import zipfile
import platform
import re
import struct
import subprocess
import threading
import time
import ssl
import ipaddress
import hashlib
import hmac
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from component_manager import list_available as component_candidates, list_imported as imported_components, import_candidate, import_official_package, qualify_component, promote_official
from component_policy import (capture_hardware_target, load_target, save_target, developer_authorized, DEVELOPER_TOKEN)
from hardware_advisor import advise as hardware_advise, safety_report, \
    required_mc_formats, required_playback_format, required_capture_format, \
    probed_device_capabilities, _format_guardian_check
from mc_input_listener import McInputWatcher, build_input_stream, parse_simulated_geometry, probe_sample_words, read_capture_stream_facts
from cpu_benchmark import current_report as cpu_benchmark_report, start_benchmark as start_cpu_benchmark
import audio_devices
from platform_paths import user_data_dir
from strict_json import loads_strict, read_json_file, StrictJSONError
from staged_config_store import atomic_json_write
from configuration_manager import parse_config_file
from config_validation import pcm_precision_supported, canonical_profile
from pipeline_overview import pipeline_catalog
from test_observer import TestObserverError, observer_snapshot
from virtual_audio import (DEFAULT_CONFIG as SIM_DEFAULT_CONFIG, default_state as default_simulation_state,
                           load_state as load_simulation_state, save_state as save_simulation_state,
                           virtual_inventory, resolve_virtual_endpoint, pcm_direct_report)
from connector_compatibility import list_audio_ports, check_connection, validate_connections, load_saved_connections, save_connections
from patchbay import (DEFAULT_GRAPH as PATCHBAY_DEFAULT_GRAPH, load_graph as load_patchbay_graph, save_graph as save_patchbay_graph, validate_graph as validate_patchbay_graph, load_runtime as load_patchbay_runtime, apply_virtual_graph, stop_virtual_graph)
from phase5_qualification import snapshot as phase5_snapshot, start_campaign as start_phase5_campaign
from controllers.health_status import HealthStatusController
from controllers.virtual_dac_lab import VirtualDacLabController
from controllers.patchbay import PatchbayController
from controllers.config_apply import ConfigApplyController
from controllers.control import ControlController
from controllers.components import ComponentsController

HERE = Path(__file__).resolve().parent

PROJECT = HERE.parent / "dsp-evolution"
VERSION = "2.3.0-rc3"
CONFIG_PATH = Path(os.environ.get("CHRONAURA_CONFIG", PROJECT / "config" / "chronaura.conf"))
STATUS_PATH = Path(os.environ.get("CHRONAURA_STATUS", user_data_dir() / "runtime-status.json" if platform.system() == "Windows" else "/run/chronaura-2.3/status.json"))
STAGED_PATH = Path(os.environ.get(
    "CHRONAURA_STAGED_CONFIG",
    Path(os.environ.get("XDG_CONFIG_HOME", user_data_dir() / "config" if platform.system() == "Windows" else Path.home() / ".config")) / "chronaura-studio" / "staged.json",
))
CONTROL_PATH = Path(os.environ.get("CHRONAURA_CONTROL", STAGED_PATH.parent / "control"))
SCOPE_PATH = Path(os.environ.get("CHRONAURA_SCOPE", str(STATUS_PATH) + ".scope.json"))
CONTROL_LOCK = threading.Lock()
CONFIG_WRITE_LOCK = threading.RLock()
SIMULATION_PATH = Path(os.environ.get("CHRONAURA_SIMULATION_STATE", user_data_dir() / "studio-simulation.json"))
PATCHBAY_PATH = Path(os.environ.get("CHRONAURA_PATCHBAY_STATE", user_data_dir() / "patchbay-staged.json"))
PATCHBAY_RUNTIME_PATH = Path(os.environ.get("CHRONAURA_PATCHBAY_RUNTIME_STATE", user_data_dir() / "patchbay-virtual-runtime.json"))
PHYSICAL_PATCHBAY_PATH = Path(os.environ.get("CHRONAURA_PHYSICAL_PATCHBAY_STATE", user_data_dir() / "physical-audio-patchbay.json"))
MODULATOR_CATALOG = PROJECT / "profiles" / "modulators.json"
FILTER_CATALOG = PROJECT / "filters" / "catalog.json"
SERVICE_NAME = os.environ.get("CHRONAURA_ENGINE_SERVICE", "chronaura-2.3-engine.service")
ENGINE_CONTROL_HELPER = Path(os.environ.get("CHRONAURA_ENGINE_CONTROL_HELPER", "/usr/local/sbin/chronaura-2.3-ctl"))
LAB_WORKSPACE = Path(os.environ.get("CHRONAURA_LAB_WORKSPACE", user_data_dir() / "lab-workspace" if platform.system() == "Windows" else "/var/lib/chronaura-lab/workspace")).resolve()
# The Lab broker is part of Studio, but its worker is always a separate offline process.
os.environ.setdefault("CHRONAURA_LAB_WORKSPACE", str(LAB_WORKSPACE))
from virtual_dac_lab.service import LAB_SERVICE
from simulation_engine import snapshot as simulation_engine_snapshot, command as simulation_engine_command
LAN_MODE = os.environ.get("CHRONAURA_STUDIO_LAN_MODE", "0") == "1"
# Trusted closed-LAN access (explicit operator opt-in): HTTP bind on LAN without
# login, but every request is still restricted to private/loopback clients and
# same-host Origin checks. Ignored when LAN_MODE=1 (full TLS+PBKDF2 auth wins).
LAN_TRUSTED_MODE = os.environ.get("CHRONAURA_STUDIO_LAN_TRUSTED", "0") == "1"
AUTH_FILE = Path(os.environ.get("CHRONAURA_STUDIO_AUTH_FILE", "/etc/chronaura-2.3/studio.auth"))
TLS_CERT_FILE = Path(os.environ.get("CHRONAURA_STUDIO_TLS_CERT", "/etc/chronaura-2.3/tls/studio.crt"))
TLS_KEY_FILE = Path(os.environ.get("CHRONAURA_STUDIO_TLS_KEY", "/etc/chronaura-2.3/tls/studio.key"))
TLS_CA_CERT_FILE = Path(os.environ.get("CHRONAURA_STUDIO_TLS_CA_CERT", "/etc/chronaura-2.3/tls/studio-ca.crt"))
ALLOWED_MODULATORS = {
    "ca.ref.05", "ca.temporal.07", "ca.dynamic.05", "ca.multistage.32", "ca.feedback.05"
}
BUILTIN_EQ_PROFILES = {"off", "amir", "q-acoustics-3020i-asr-amir"}
DECLARED_ROUTES = {
    "GET": {
        "/api/v1/health", "/api/v1/simulation", "/api/v1/capabilities",
        "/api/v1/devices", "/api/v1/patchbay", "/api/v1/status",
        "/api/v1/telemetry", "/api/v1/config", "/api/v1/profiles",
        "/api/v1/analyzer", "/api/v1/components", "/api/v1/developer/status",
        "/api/v1/hardware/target", "/api/v1/advisor", "/api/v1/safety",
        "/api/v1/benchmark", "/api/v1/phase5", "/api/v1/test-observer",
        "/api/v1/mc-listener",
        "/api/v1/virtual-dac-lab/health", "/api/v1/virtual-dac-lab/jobs",
        "/api/v1/virtual-dac-lab/candidates", "/api/v1/virtual-dac-lab/sources",
        "/api/v1/physical-patchbay/ports", "/api/v1/physical-patchbay/connections",
    },
    "PUT": {"/api/v1/simulation", "/api/v1/patchbay/staged", "/api/v1/config/staged"},
    "POST": {
        "/api/v1/benchmark/run", "/api/v1/components/import", "/api/v1/components/select",
        "/api/v1/components/upload", "/api/v1/components/import-official",
        "/api/v1/components/qualify", "/api/v1/components/promote",
        "/api/v1/config/apply", "/api/v1/patchbay/apply", "/api/v1/patchbay/stop",
        "/api/v1/cpu-scheduler/validate", "/api/v1/cpu-scheduler/apply",
        "/api/v1/cpu-scheduler/rollback",
        "/api/v1/phase5/run", "/api/v1/developer/hardware-target/capture",
        "/api/v1/control", "/api/v1/analyzer/mode", "/api/v1/virtual-dac-lab/jobs",
        "/api/v1/virtual-dac-lab/sources/upload",
        "/api/v1/physical-patchbay/connections", "/api/v1/physical-patchbay/validate",
        "/api/v1/engine/start", "/api/v1/engine/stop", "/api/v1/engine/restart",
    },
}



def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def field(value, unit="", source="", state="unavailable", note=None):
    result = {"value": value, "unit": unit, "source": source, "state": state, "timestamp": utc_now()}
    if note:
        result["note"] = note
    return result


def read_text(path: Path) -> str | None:
    try:
        return path.read_text(errors="replace")
    except (OSError, PermissionError):
        return None


def parse_config(path: Path = CONFIG_PATH) -> dict:
    return parse_config_file(path)


def fir_geometry(filter_id: object) -> dict | None:
    """Return verified FIR input/output geometry from catalog or imported manifest."""
    if not isinstance(filter_id, str) or not filter_id.strip():
        return None
    base = Path(filter_id).name
    catalog = load_json(FILTER_CATALOG, {})
    entry = (catalog.get("filters") or {}).get(base) if isinstance(catalog, dict) else None
    if isinstance(entry, dict):
        try:
            fs_in = int(entry.get("fs_in"))
            oversampling = int(entry.get("oversampling"))
            fs_out = int(entry.get("fs_out", fs_in * oversampling))
            if fs_in <= 0 or oversampling <= 0 or fs_out != fs_in * oversampling:
                return None
            return {"source": "official-filter-catalog", "filter": base,
                    "sample_rate_in_hz": fs_in, "oversampling": oversampling,
                    "sample_rate_out_hz": fs_out}
        except (TypeError, ValueError):
            return None
    for item in imported_components().get("filters", []):
        if not isinstance(item, dict) or item.get("path") != filter_id:
            continue
        try:
            fs_in = int(item.get("sample_rate"))
            oversampling = int(item.get("oversampling"))
            fs_out = fs_in * oversampling
            if fs_in <= 0 or oversampling <= 0:
                return None
            return {"source": "imported-component-manifest", "filter": base,
                    "sample_rate_in_hz": fs_in, "oversampling": oversampling,
                    "sample_rate_out_hz": fs_out,
                    "runtime_eligible": item.get("runtime_eligible") is True}
        except (TypeError, ValueError):
            return None
    return None


def evaluate_dsd_fir_geometry(config: dict) -> dict:
    """Fail-closed geometry gate for the DSD256 encoder input.

    FIR path: CAF output must be 352800/705600 Hz. Direct 1:1 path: native
    capture rate must be 44100/88200/176400 Hz (half-band cascade to the
    11289600 Hz DSD256 clock); no FIR geometry is required or consulted.
    """
    path_mode = str(config.get("path_mode", "fir"))
    output_mode = str(config.get("output_mode", "pcm"))
    if output_mode != "dsd256":
        return {"state": "not-applicable", "required_output_rates_hz": [352800, 705600]}
    if path_mode == "direct":
        raw_rate = config.get("capture_rate")
        try:
            rate = int(raw_rate)
        except (TypeError, ValueError):
            rate = None
        if rate not in (44100, 88200, 176400):
            return {"state": "blocked", "reason": "Direct 1:1 → DSD256 richiede capture_rate 44100, 88200 o 176400 Hz (clock DSD256 11289600 Hz).", "required_input_rates_hz": [44100, 88200, 176400]}
        return {"state": "compatible", "path": "direct_1to1", "input_rate_hz": rate, "encoder_input_rate_hz": rate, "dsd_clock_hz": 11289600, "required_output_rates_hz": [352800, 705600]}
    if path_mode != "fir":
        return {"state": "blocked", "reason": "PCM→DSD256 richiede il percorso FIR/CAF oppure Direct 1:1; PCM Direct non è ammesso."}
    geometry = fir_geometry(config.get("filter"))
    if geometry is None:
        return {"state": "blocked", "reason": "Geometria FIR non disponibile o non verificabile dal catalogo/manifest."}
    output_rate = geometry["sample_rate_out_hz"]
    result = {**geometry, "required_output_rates_hz": [352800, 705600]}
    if output_rate not in (352800, 705600):
        result.update({"state": "blocked", "reason": f"Il FIR produce {output_rate} Hz; DSD256 accetta solo 352800 o 705600 Hz."})
        return result
    result["state"] = "compatible"
    return result


# When running Studio outside systemd, follow the engine's configured control_file
# unless an explicit CHRONAURA_CONTROL override was supplied.
if "CHRONAURA_CONTROL" not in os.environ:
    _configured_control = parse_config().get("control_file")
    if _configured_control:
        CONTROL_PATH = Path(_configured_control)


def load_json(path: Path, default):
    try:
        return read_json_file(path, max_bytes=8_000_000)
    except (OSError, ValueError, StrictJSONError):
        return default


def simulation_state() -> dict:
    return load_simulation_state(SIMULATION_PATH)


def simulation_enabled() -> bool:
    return bool(simulation_state().get("enabled"))


def save_simulation_patch(patch: dict) -> dict:
    """Merge one partial UI patch into the isolated simulator configuration."""
    with CONFIG_WRITE_LOCK:
        state = simulation_state()
        config = dict(state.get("config") or SIM_DEFAULT_CONFIG)
        config.update(patch)
        state["config"] = config
        return save_simulation_state(SIMULATION_PATH, state)


def persist_staged_patch(patch: dict) -> tuple[dict | None, bool, str | None]:
    """Serialize read/merge/write so simultaneous input/output edits cannot clobber each other."""
    with CONFIG_WRITE_LOCK:
        sim = simulation_state()
        if sim.get("enabled"):
            previous = dict(sim.get("config") or SIM_DEFAULT_CONFIG)
            disk_config = dict(SIM_DEFAULT_CONFIG)
        else:
            previous = load_json(STAGED_PATH, {})
            if not isinstance(previous, dict):
                previous = {}
            disk_config = parse_config()
        effective_path = patch.get("path_mode", previous.get("path_mode", disk_config.get("path_mode", "fir")))
        effective_output = patch.get("output_mode", previous.get("output_mode", disk_config.get("output_mode", "pcm")))
        if effective_path == "direct" and effective_output not in ("pcm", "dsd256"):
            return None, bool(sim.get("enabled")), "Direct Path richiede output_mode=pcm oppure dsd256"
        if effective_path == "pcm_direct" and not sim.get("enabled"):
            return None, False, "PCM Direct Auto è disponibile solo nel Sandbox virtuale; il backend Engine nativo non la supporta ancora"
        if effective_path == "pcm_direct" and effective_output == "dsd256":
            return None, bool(sim.get("enabled")), "PCM Direct Auto non supporta PCM→DSD256"
        # MC-GUI-01: additive multichannel block, validated fail-closed.
        # Stereo patches (no 'mc' key) are completely unaffected.
        _remove_mc = "mc" in patch and patch.get("mc") is None
        if _remove_mc:
            # Explicit MC->stereo removal (input listener stereo switch):
            # drop the block from the staged config instead of persisting
            # an invalid null block that the broker would reject.
            patch = {k: v for k, v in patch.items() if k != "mc"}
        elif "mc" in patch:
            from multichannel import validate_mc_block
            _norm, _reason = validate_mc_block(patch.get("mc"))
            if _reason is not None:
                return None, bool(sim.get("enabled")), _reason
            # Persist the canonical (JSON-serializable) normalized block.
            _canonical = dict(_norm)
            _canonical["channel_gain_db"] = {str(k): v for k, v in _norm["channel_gain_db"].items()}
            _canonical["channel_delay_samples"] = {str(k): v for k, v in _norm["channel_delay_samples"].items()}
            if _canonical.get("sample_rate") is None:
                _canonical.pop("sample_rate", None)
            patch = dict(patch)
            patch["mc"] = _canonical
        geometry_config = dict(disk_config)
        geometry_config.update(previous)
        geometry_config.update(patch)
        geometry_guard = evaluate_dsd_fir_geometry(geometry_config)
        if geometry_guard["state"] == "blocked":
            return None, bool(sim.get("enabled")), geometry_guard["reason"]
        effective_bits = patch.get("bits", previous.get("bits", disk_config.get("bits", 24)))
        effective_container = patch.get("pcm_container_bits", previous.get("pcm_container_bits", disk_config.get("pcm_container_bits", 32)))
        if effective_path not in ("direct", "pcm_direct") and effective_output == "pcm" and not pcm_precision_supported(effective_bits, effective_container):
            return None, bool(sim.get("enabled")), "precisione PCM valida incompatibile con il contenitore selezionato"
        previous.update(patch)
        if _remove_mc:
            previous.pop("mc", None)
        # Canonicalize dither for the root broker: staged must carry only
        # dither_mode (the broker derives the boolean itself). This also
        # migrates staged files written by older builds that saved both.
        if "dither_mode" in previous:
            previous.pop("dither", None)
        elif "dither" in previous:
            previous["dither_mode"] = "tpdf" if previous.pop("dither") else "off"
        previous["saved_at"] = utc_now()
        previous["state"] = "simulation-saved" if sim.get("enabled") else "staged-not-applied"
        # API presentation keeps the legacy boolean derived from dither_mode;
        # the persisted staged file (above) carries only dither_mode.
        presented = dict(previous)
        if "dither_mode" in presented:
            presented["dither"] = presented["dither_mode"] != "off"
        if sim.get("enabled"):
            sim["config"] = previous
            save_simulation_state(SIMULATION_PATH, sim)
            return presented, True, None
        try:
            atomic_json_write(STAGED_PATH, previous)
        except (OSError, ValueError, TypeError) as exc:
            return None, False, f"impossibile salvare la configurazione staged: {exc}"
        return presented, False, None


def simulation_config_payload() -> dict:
    state = simulation_state()
    cfg = dict(state.get("config") or SIM_DEFAULT_CONFIG)
    fields = {
        "filter": cfg.get("filter"), "audio_backend": "virtual", "path_mode": cfg.get("path_mode"),
        "capture_rate": cfg.get("capture_rate"), "direct_eq": cfg.get("direct_eq"),
        "direct_asrc": cfg.get("direct_asrc"), "direct_clock_monitor": cfg.get("direct_clock_monitor"),
        "pcm_direct_bits": cfg.get("pcm_direct_bits"),
        "output_mode": cfg.get("output_mode"), "dsd_modulator": cfg.get("dsd_modulator"),
        "capture_match": cfg.get("capture_match"), "capture_dev": cfg.get("capture_dev"),
        "playback_match": cfg.get("playback_match"), "playback_dev": cfg.get("playback_dev"),
        "gain_db": cfg.get("gain_db"), "bits": cfg.get("bits"),
        "pcm_container_bits": cfg.get("pcm_container_bits"), "dither": cfg.get("dither"),
        "dither_mode": cfg.get("dither_mode", "tpdf" if cfg.get("dither", True) else "off"),
        "eq_auto_headroom": cfg.get("eq_auto_headroom", True),
        "eq": cfg.get("eq"), "drift": cfg.get("drift"),
    }
    configured = {key: field(value, source="ChronAura virtual sandbox", state="virtual-default") for key, value in fields.items()}
    staged = dict(cfg)
    staged.update({"state": "simulation-saved", "simulation": True, "saved_at": state.get("updated_at")})
    return {"schema": "1.0", "mode": "simulation", "simulation": True,
            "source": "isolated virtual sandbox state", "configured": configured, "staged": staged,
            "pcm_direct": pcm_direct_report(cfg) if cfg.get("path_mode") == "pcm_direct" else None}


def cpu_info() -> dict:
    if platform.system() == "Windows":
        return {"model": platform.processor() or "unknown", "architecture": platform.machine(),
                "logical_cpus": os.cpu_count(),
                "isa": {"sse2": None, "sse4.1": None, "sse4.2": None, "avx": None, "avx2": None, "fma": None}}
    raw = read_text(Path("/proc/cpuinfo")) or ""
    model = next((x.split(":", 1)[1].strip() for x in raw.splitlines() if x.lower().startswith("model name")), platform.processor() or "N/D")
    flags_line = next((x.split(":", 1)[1].strip() for x in raw.splitlines() if x.lower().startswith("flags")), "")
    flags = set(flags_line.split())
    mapping = {"sse2": "sse2", "sse4_1": "sse4.1", "sse4_2": "sse4.2", "avx": "avx", "avx2": "avx2", "fma": "fma"}
    isa = {label: (token in flags) for token, label in mapping.items()}
    return {"model": model, "architecture": platform.machine(), "logical_cpus": os.cpu_count(), "isa": isa}


def read_cpu_counters() -> tuple[int, int] | None:
    raw = read_text(Path("/proc/stat"))
    if not raw:
        return None
    first = raw.splitlines()[0].split()
    if not first or first[0] != "cpu" or len(first) < 5:
        return None
    values = [int(x) for x in first[1:9]]
    idle = values[3] + (values[4] if len(values) > 4 else 0)
    return sum(values), idle


def parse_cpu_core_counters(raw: str) -> dict[int, tuple[int, int]]:
    counters = {}
    for line in raw.splitlines():
        match = re.match(r"^cpu(\d+)\s+(.+)$", line)
        if not match:
            continue
        try:
            values = [int(value) for value in match.group(2).split()[:8]]
        except ValueError:
            continue
        if len(values) < 4:
            continue
        idle = values[3] + (values[4] if len(values) > 4 else 0)
        counters[int(match.group(1))] = (sum(values), idle)
    return counters


def read_cpu_core_counters() -> dict[int, tuple[int, int]] | None:
    if platform.system() != "Linux":
        return None
    raw = read_text(Path("/proc/stat"))
    return parse_cpu_core_counters(raw) if raw else None


def parse_thread_cpu_ticks(raw: str) -> int | None:
    closing_parenthesis = raw.rfind(")")
    if closing_parenthesis < 0:
        return None
    fields = raw[closing_parenthesis + 1:].split()
    if len(fields) < 13:
        return None
    try:
        return int(fields[11]) + int(fields[12])
    except ValueError:
        return None


def read_engine_thread_counters(status: dict) -> dict[str, tuple[int, int]]:
    if platform.system() != "Linux":
        return {}
    engine = status.get("engine") or {}
    pid = engine.get("pid")
    if type(pid) is not int or pid <= 0:
        return {}
    placement = ((status.get("startup") or {}).get("thread_placement") or {})
    counters = {}
    for role in ("capture", "dsp", "control"):
        thread_id = (placement.get(role) or {}).get("thread_id")
        if type(thread_id) is not int or thread_id <= 0:
            continue
        raw = read_text(Path(f"/proc/{pid}/task/{thread_id}/stat"))
        ticks = parse_thread_cpu_ticks(raw) if raw else None
        if ticks is not None:
            counters[role] = (thread_id, ticks)
    return counters


def cpu_core_utilization(
    previous: dict[int, tuple[int, int]] | None,
    current: dict[int, tuple[int, int]] | None,
    elapsed: float,
) -> list[dict]:
    if previous is None or current is None or elapsed <= 0:
        return []
    samples = []
    for cpu_id, (total, idle) in sorted(current.items()):
        prior = previous.get(cpu_id)
        if prior is None:
            continue
        total_delta = total - prior[0]
        idle_delta = idle - prior[1]
        if total_delta <= 0 or idle_delta < 0:
            continue
        utilization = max(0.0, min(100.0, 100.0 * (total_delta - idle_delta) / total_delta))
        samples.append({"cpu_id": cpu_id, "utilization_pct": round(utilization, 1), "state": "measured"})
    return samples


def engine_thread_utilization(
    previous: dict[str, tuple[int, int]],
    current: dict[str, tuple[int, int]],
    elapsed: float,
) -> list[dict]:
    if elapsed <= 0:
        return []
    try:
        ticks_per_second = int(os.sysconf("SC_CLK_TCK"))
    except (OSError, ValueError, AttributeError):
        return []
    if ticks_per_second <= 0:
        return []
    samples = []
    for role, (thread_id, ticks) in sorted(current.items()):
        prior = previous.get(role)
        if prior is None or prior[0] != thread_id:
            continue
        delta_ticks = ticks - prior[1]
        if delta_ticks < 0:
            continue
        utilization = max(0.0, min(100.0, 100.0 * delta_ticks / ticks_per_second / elapsed))
        samples.append({"role": role, "thread_id": thread_id,
                        "utilization_pct": round(utilization, 1), "state": "measured"})
    return samples


class StudioState:
    def __init__(self):
        self._last_cpu = read_cpu_counters()
        self._last_cpu_cores = read_cpu_core_counters()
        self._last_engine_threads = {}
        self._last_at = time.monotonic()

    def devices(self):
        sim = simulation_state()
        if sim.get("enabled"):
            cfg = dict(sim.get("config") or SIM_DEFAULT_CONFIG)
            return virtual_inventory(config=cfg, staged=cfg, runtime={})
        runtime = load_json(STATUS_PATH, None) or {}
        staged = load_json(STAGED_PATH, {}) or {}
        return audio_devices.enumerate_devices(config=parse_config(), runtime=runtime, staged=staged)

    def capabilities(self):
        cpu = cpu_info()
        alsa_cards = read_text(Path("/proc/asound/cards"))
        os_release = read_text(Path("/etc/os-release")) or ""
        os_name = next((x.split("=", 1)[1].strip().strip('"') for x in os_release.splitlines() if x.startswith("PRETTY_NAME=")), platform.platform())
        config = parse_config()
        is_windows = platform.system() == "Windows"
        inventory_label = "WASAPI/MMDevice: probe nativo non eseguito" if is_windows else ("ALSA rilevate" if alsa_cards else "ALSA non disponibili")
        return {
            "schema": "1.0",
            "platform": {"os": field(os_name, source="/etc/os-release" if not is_windows else "platform.platform", state="host"), "architecture": field(cpu["architecture"], source="platform.machine", state="host")},
            "cpu": {"model": field(cpu["model"], source="platform.processor" if is_windows else "/proc/cpuinfo", state="host" if is_windows else "kernel"), "logical_cpus": field(cpu["logical_cpus"], "threads", "os.cpu_count", "host" if is_windows else "kernel"), "isa": {k: field(v, source="not-probed-on-Windows" if is_windows else "/proc/cpuinfo", state="unknown" if is_windows else "kernel") for k, v in cpu["isa"].items()}},
            "audio": {"backend_configured": field(config.get("audio_backend", "not-configured" if is_windows else "alsa"), source=str(CONFIG_PATH), state="configured" if config.get("audio_backend") else "default-unconfigured"), "inventory_label": field(inventory_label, source="WASAPI/MMDevice probe" if is_windows else "/proc/asound/cards", state="not-probed" if is_windows else ("kernel" if alsa_cards is not None else "unavailable")), "alsa_proc_available": field(None if is_windows else (alsa_cards is not None), source="not-applicable-on-Windows" if is_windows else "/proc/asound/cards", state="not-applicable" if is_windows else ("kernel" if alsa_cards is not None else "unavailable")), "alsa_cards": field(None if is_windows else (alsa_cards.strip() if alsa_cards else None), source="not-applicable-on-Windows" if is_windows else "/proc/asound/cards", state="not-applicable" if is_windows else ("kernel" if alsa_cards else "unavailable"))},
            "target_isa_policy": {"minimum": "SSE2", "optional": ["SSSE3", "SSE4.1", "SSE4.2"], "avx": False, "avx2": False, "fma": False, "sse2": True, "sse4_1": False, "sse4_2": False},
        }

    def status(self):
        if simulation_enabled():
            return {
                "schema": "1.0", "connected": False,
                "service": field("sandbox", source="ChronAura virtual simulation", state="virtual"),
                "engine_status_file": field(None, source="simulation isolation", state="not-read"),
                "engine": None, "availability": "simulation-only",
                "simulation": True, "timestamp": utc_now(),
            }
        engine_json = load_json(STATUS_PATH, None)
        active_state = "unavailable"
        service_source = "systemctl"
        try:
            proc = subprocess.run(["systemctl", "show", SERVICE_NAME, "--property=ActiveState", "--value"],
                                  capture_output=True, text=True, timeout=1.5, check=False)
            if proc.returncode == 0 and proc.stdout.strip():
                active_state = proc.stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            service_source = "systemctl unavailable"
        return {
            "schema": "1.0",
            "connected": engine_json is not None,
            "service": field(active_state, source=service_source, state="kernel" if active_state != "unavailable" else "unavailable", note=SERVICE_NAME),
            "engine_status_file": field(str(STATUS_PATH), source="Studio setting", state="configured"),
            "engine": engine_json if engine_json is not None else None,
            "availability": "connected" if engine_json is not None else "not-connected",
            "timestamp": utc_now(),
        }

    def telemetry(self):
        if simulation_enabled():
            now = time.monotonic()
            elapsed = max(0.0, now - self._last_at)
            self._last_at = now
            return {
                "schema": "1.0",
                "host_cpu_total": field(None, "%", "not sampled in virtual sandbox", "unavailable"),
                "host_cpu_per_core": field([], "%", "virtual sandbox", "not-measured"),
                "sample_interval": field(round(elapsed, 3), "s", "Studio sampling", "measured"),
                "engine_dsp_load": field(None, "%", "virtual sandbox", "not-measured"),
                "engine_cpu_per_thread": field([], "%", "virtual sandbox", "not-measured"),
                "max_gap": field(None, "ms", "virtual sandbox", "not-measured"),
                "xruns": field(None, "count", "virtual sandbox", "not-measured"),
                "fifo_fill_ms": field(None, "ms", "virtual sandbox", "not-measured"),
                "clock_drift": field(None, "ppm", "virtual sandbox", "not-measured"),
                "engine_status_present": field(False, source="simulation isolation", state="virtual"),
                "simulation": True,
            }
        now = time.monotonic()
        current = read_cpu_counters()
        cpu_value = None
        if current is not None and self._last_cpu is not None:
            dt = max(0.0, current[0] - self._last_cpu[0])
            di = max(0.0, current[1] - self._last_cpu[1])
            if dt > 0:
                cpu_value = max(0.0, min(100.0, 100.0 * (dt - di) / dt))
        self._last_cpu = current
        elapsed = now - self._last_at
        self._last_at = now
        status = load_json(STATUS_PATH, None)
        current_cores = read_cpu_core_counters()
        core_samples = cpu_core_utilization(self._last_cpu_cores, current_cores, elapsed)
        self._last_cpu_cores = current_cores
        current_threads = read_engine_thread_counters(status or {})
        thread_samples = engine_thread_utilization(self._last_engine_threads, current_threads, elapsed)
        self._last_engine_threads = current_threads
        linux_telemetry = platform.system() == "Linux"
        dsp = (status or {}).get("dsp", {})
        drift = dsp.get("drift", {})
        capture = (status or {}).get("capture", {})
        playback = (status or {}).get("playback", {})
        cap_errors = capture.get("errors", {})
        play_errors = playback.get("errors", {})
        xrun_count = None
        if isinstance(cap_errors.get("xruns"), (int, float)) and isinstance(play_errors.get("xruns"), (int, float)):
            xrun_count = cap_errors["xruns"] + play_errors["xruns"]
        return {
            "schema": "1.0",
            "host_cpu_total": field(round(cpu_value, 1) if cpu_value is not None else None, "%", "/proc/stat delta", "measured" if cpu_value is not None else "unavailable", "CPU host totale, non CPU del solo engine"),
            "host_cpu_per_core": field(core_samples, "%", "/proc/stat per-core deltas",
                                       "measured" if core_samples else ("sampling-or-unavailable" if linux_telemetry else "not-supported"),
                                       "Linux /proc/stat; il primo campione o i contatori non sono ancora disponibili" if linux_telemetry else "Telemetria per-core non implementata su questa piattaforma"),
            "sample_interval": field(round(elapsed, 3), "s", "Studio sampling", "measured"),
            "engine_dsp_load": field(dsp.get("cpu_pct"), "%", str(STATUS_PATH) + " -> dsp.cpu_pct", "measured" if isinstance(dsp.get("cpu_pct"), (int, float)) else "unavailable"),
            "engine_cpu_per_thread": field(thread_samples, "%", "/proc/<pid>/task/<tid>/stat deltas",
                                           "measured" if thread_samples else ("sampling-or-unavailable" if linux_telemetry else "not-supported"),
                                           "Linux /proc/<pid>/task/<tid>/stat; richiede TID leggibili e un secondo campione" if linux_telemetry else "Telemetria per-thread non implementata su questa piattaforma"),
            "max_gap": field(dsp.get("max_gap_ms"), "ms", str(STATUS_PATH) + " -> dsp.max_gap_ms", "measured" if isinstance(dsp.get("max_gap_ms"), (int, float)) else "unavailable"),
            "xruns": field(xrun_count, "count", str(STATUS_PATH) + " -> capture/playback.errors", "measured" if xrun_count is not None else "unavailable"),
            "fifo_fill_ms": field(drift.get("fill_ms"), "ms", str(STATUS_PATH) + " -> dsp.drift.fill_ms", "measured" if isinstance(drift.get("fill_ms"), (int, float)) else "unavailable"),
            "clock_drift": field(drift.get("estimated_ppm") if isinstance(drift.get("estimated_ppm"), (int, float)) else drift.get("ratio_ppm"), "ppm", str(STATUS_PATH) + " -> dsp.drift.estimated_ppm/ratio_ppm", "measured" if isinstance(drift.get("estimated_ppm"), (int, float)) or isinstance(drift.get("ratio_ppm"), (int, float)) else "unavailable"),
            "engine_status_present": field(status is not None, source=str(STATUS_PATH), state="measured"),
        }

    def analyzer(self):
        status = load_json(STATUS_PATH, None)
        engine_mode = ((status or {}).get("analyzer") or {}).get("mode", "off")
        snapshot = load_json(SCOPE_PATH, None) if engine_mode == "scope" else None
        return {
            "schema": "1.0",
            "engine_connected": status is not None,
            "mode": engine_mode,
            "available": snapshot is not None,
            "snapshot": snapshot,
            "control_path": str(CONTROL_PATH),
            "timestamp": utc_now(),
        }

    def config(self):
        if simulation_enabled():
            return simulation_config_payload()
        values = parse_config()
        staged = load_json(STAGED_PATH, {})
        if isinstance(staged, dict) and "dither" not in staged and "dither_mode" in staged:
            staged = dict(staged)
            staged["dither"] = staged["dither_mode"] != "off"
        # Expose only audio-operational settings; no unrelated host configuration.
        filter_raw = values.get("filter", "")
        return {
            "schema": "1.0",
            "source": str(CONFIG_PATH),
            "configured": {
                "filter": field(Path(filter_raw).name if filter_raw else None, source=str(CONFIG_PATH), state="configured"),
                "audio_backend": field(values.get("audio_backend", "alsa"), source=str(CONFIG_PATH), state="configured"),
                "path_mode": field(values.get("path_mode", "fir"), source=str(CONFIG_PATH), state="configured"),
                "capture_rate": field(values.get("capture_rate"), "Hz", str(CONFIG_PATH), "configured"),
                "direct_eq": field(values.get("direct_eq", "off"), source=str(CONFIG_PATH), state="configured"),
                "direct_asrc": field(values.get("direct_asrc", "off"), source=str(CONFIG_PATH), state="configured"),
                "direct_clock_monitor": field(values.get("direct_clock_monitor", "true"), source=str(CONFIG_PATH), state="configured"),
                "output_mode": field(values.get("output_mode"), source=str(CONFIG_PATH), state="configured"),
                "dsd_modulator": field(canonical_profile(values.get("dsd_modulator", "ca.ref.05")), source=str(CONFIG_PATH), state="configured"),
                "capture_match": field(values.get("capture_match"), source=str(CONFIG_PATH), state="configured"),
                "capture_dev": field(values.get("capture_dev"), source=str(CONFIG_PATH), state="configured"),
                "playback_match": field(values.get("playback_match"), source=str(CONFIG_PATH), state="configured"),
                "playback_dev": field(values.get("playback_dev"), source=str(CONFIG_PATH), state="configured"),
                "gain_db": field(values.get("gain_db"), "dB", str(CONFIG_PATH), "configured"),
                "bits": field(int(values.get("bits", "24")) if values.get("bits", "24").isdigit() else None, "bit", str(CONFIG_PATH), "configured"),
                "pcm_container_bits": field(int(values.get("pcm_container_bits", "32")) if values.get("pcm_container_bits", "32").isdigit() else None, "bit", str(CONFIG_PATH), "configured"),
                "dither": field(values.get("dither", "on").lower() in ("on", "1", "true", "yes"), source=str(CONFIG_PATH), state="configured"),
                "dither_mode": field(values.get("dither_mode", "tpdf" if values.get("dither", "on").lower() in ("on", "1", "true", "yes") else "off"), source=str(CONFIG_PATH), state="configured"),
                "eq_auto_headroom": field(values.get("eq_auto_headroom", "true").lower() in ("on", "1", "true", "yes"), source=str(CONFIG_PATH), state="configured"),
                "eq": field(values.get("eq"), source=str(CONFIG_PATH), state="configured"),
                "drift": field(values.get("drift"), source=str(CONFIG_PATH), state="configured"),
                "cpu_capture": field(values.get("cpu_capture", "auto"), source=str(CONFIG_PATH), state="configured"),
                "cpu_dsp": field(values.get("cpu_dsp", "auto"), source=str(CONFIG_PATH), state="configured"),
                "cpu_control": field(values.get("cpu_control", "auto"), source=str(CONFIG_PATH), state="configured"),
                "rt_capture": field(int(values.get("rt_capture", "0")) if str(values.get("rt_capture", "0")).isdigit() else None, "priority", str(CONFIG_PATH), "configured"),
                "rt_dsp": field(int(values.get("rt_dsp", "0")) if str(values.get("rt_dsp", "0")).isdigit() else None, "priority", str(CONFIG_PATH), "configured"),
            },
            "staged": staged,
        }

    def profiles(self):
        return {
            "schema": "1.0",
            "modulators": load_json(MODULATOR_CATALOG, {"profiles": []}),
            "filters": load_json(FILTER_CATALOG, {"filters": {}}),
            "eq": {"profiles": [{
                "id": "q-acoustics-3020i-asr-amir",
                "label": "Q Acoustics 3020i – ASR / Amir",
                "category": "built-in-parametric-eq",
                "version": "engine-resident",
                "validation": "provenance-needs-verification",
                "runtime_eligible": True,
                "description": "Preset residente nel motore; la provenienza della misura resta da verificare.",
            }]},
            "dither": {
                "implemented": True,
                "position": "after gain/headroom and before final PCM quantizer",
                "pcm_only": True,
                "default": "tpdf",
                "modes": [
                    {"id": "off", "label": "Off", "status": "implemented"},
                    {"id": "tpdf", "label": "TPDF", "status": "implemented"},
                    {"id": "hp_tpdf", "label": "HP-TPDF", "status": "experimental"},
                    {"id": "tpdf_ns1", "label": "TPDF + NS1", "status": "experimental"},
                    {"id": "tpdf_ns2", "label": "TPDF + NS2", "status": "experimental"},
                    {"id": "hp_tpdf_ns1", "label": "HP-TPDF + NS1", "status": "experimental"},
                    {"id": "hp_tpdf_ns2", "label": "HP-TPDF + NS2", "status": "experimental"},
                ],
                "excluded_paths": ["direct_bypass", "pcm_to_dsd"],
            },
            "noise_reduction": {
                "implemented": False,
                "sandbox_prototype": True,
                "runtime_eligible": False,
                "algorithm": "Ephraim-Malah log-MMSE con profilo di rumore acquisito offline",
                "position": "Sandbox offline, prima del FIR",
                "pcm_only": True,
                "profiles": [{"id": "mmse_log_2048_75", "status": "experimental-sandbox-only", "fft_size": 2048, "overlap_percent": 75}],
                "reason": "Prototipo offline Sandbox; richiede un riferimento noise-only e non è collegato al thread realtime. Non confondere NR con dither o Noise Shaping.",
            },
            "pipeline": pipeline_catalog(),
        }

    def components(self):
        target=load_target()
        return {"schema":"chronaura-components/2", "available":component_candidates(),
                "imported":imported_components(),
                "hardware_target":{"configured":bool(target),"fingerprint":target.get("fingerprint") if target else None,"label":target.get("label") if target else None},
                "developer_mode":{"available":bool(DEVELOPER_TOKEN),"promotion_requires_local_qualification":True},
                "policy":"Importazione sempre in quarantena. Nessun CAF/CAEQ diventa runtime-eligible senza report locale legato all'Hardware Target. Le specifiche modulatori non sono eseguibili: un nuovo modulatore richiede kernel C++ integrato, build e regressione.",
                "timestamp":utc_now()}

    def preflight_configuration(self):
        simulation = simulation_state()
        if simulation.get("enabled"):
            virtual_config = dict(simulation.get("config") or SIM_DEFAULT_CONFIG)
            values = {
                key: "on" if value is True else "off" if value is False else str(value)
                for key, value in virtual_config.items()
            }
            source = "simulation"
            state = "simulated"
            saved_at = simulation.get("updated_at")
            applied_at = None
            note = "Configurazione virtuale; le capacità host sono reali, ma non viene qualificato o negoziato alcun dispositivo audio."
            runtime_status = None
        else:
            values = parse_config()
            staged_error = None
            try:
                staged = read_json_file(STAGED_PATH, max_bytes=8_000_000)
            except FileNotFoundError:
                staged = {}
            except (OSError, ValueError) as exc:
                staged = {}
                staged_error = f"Configurazione staged non leggibile: {exc}"
            if not isinstance(staged, dict):
                staged = {}
                staged_error = "Configurazione staged non valida: atteso un oggetto JSON."
            for key, value in staged.items():
                if key in {"path_mode", "capture_rate", "direct_eq", "direct_asrc", "direct_clock_monitor", "filter", "output_mode", "dsd_modulator", "eq", "gain_db", "drift", "bits", "pcm_container_bits", "dither", "dither_mode", "eq_auto_headroom", "capture_match", "capture_dev", "playback_match", "playback_dev"}:
                    values[key] = "on" if value is True else "off" if value is False else str(value)
            saved_at = staged.get("saved_at")
            applied_at = staged.get("applied_at")
            if staged_error:
                source = "unavailable"
                state = "unavailable"
                note = staged_error
            elif staged and staged.get("state") != "applied":
                source = "staged"
                state = "staged-not-applied"
                note = "Valutata la configurazione installata insieme alle modifiche staged; il file Engine non è stato aggiornato."
            elif staged.get("state") == "applied":
                source = "applied"
                state = "applied"
                note = "La configurazione staged è marcata applicata; questo non certifica che il runtime sia avviato con tali parametri."
            else:
                source = "configured"
                state = "configured"
                note = "Valutata la configurazione installata; lo stato runtime è verificato separatamente."
            runtime_status = load_json(STATUS_PATH, None)

        evaluation = {
            "configuration_source": source,
            "configuration_state": state,
            "saved_at": saved_at,
            "applied_at": applied_at,
            "runtime_status_file_loaded": runtime_status is not None,
            "note": note,
        }
        return values, evaluation, runtime_status

    def effective_config(self):
        return self.preflight_configuration()[0]

    def advisor(self):
        config, evaluation, runtime_status = self.preflight_configuration()
        report = hardware_advise(config, runtime_status)
        report["evaluation"] = evaluation
        report["dsd_fir_geometry"] = evaluate_dsd_fir_geometry(config)
        return report

    def safety(self):
        config, evaluation, runtime_status = self.preflight_configuration()
        report = safety_report(config, runtime_status)
        report["evaluation"] = evaluation
        geometry = evaluate_dsd_fir_geometry(config)
        report["dsd_fir_geometry"] = geometry
        if evaluation["configuration_state"] == "unavailable":
            report["state"] = "blocked"
            report["can_start"] = False
            report["blockers"].append(evaluation["note"])
        if geometry["state"] == "blocked":
            report["state"] = "blocked"
            report["can_start"] = False
            report.setdefault("blockers", []).append(geometry["reason"])
        return report


def resolve_audio_endpoint(endpoint_id: str, direction: str):
    """Resolve an exact read-only enumerated native audio endpoint without opening it."""
    if direction not in ("capture", "playback") or not isinstance(endpoint_id, str) or not endpoint_id or len(endpoint_id) > 1024:
        return None
    sim = simulation_state()
    if sim.get("enabled"):
        return resolve_virtual_endpoint(endpoint_id, direction)
    inventory = audio_devices.enumerate_devices(config={}, runtime={})
    cards = inventory.get("cards", [])
    has_native_wasapi = any(c.get("inventory_kind") == "wasapi" for c in cards)
    for card in cards:
        # PortAudio IDs are session-local and cannot be passed to the native
        # WASAPI Engine. Only MMDevice IDs from the C++ probe are stageable,
        # unless no native WASAPI inventory is available (fallback mode).
        if platform.system() == "Windows" and has_native_wasapi and card.get("inventory_kind") == "portaudio-fallback":
            continue
        for endpoint in card.get("endpoints", []):
            if endpoint.get("id") == endpoint_id and direction in endpoint.get("directions", []):
                dev_idx = endpoint.get("device_index")
                if dev_idx is None:
                    dev_idx = card.get("device_index", 0)
                return card.get("id"), int(dev_idx)
    return None


# Backward-compatible name retained for the existing ALSA-focused test suite.
resolve_alsa_endpoint = resolve_audio_endpoint


STATE = StudioState()

HEALTH_STATUS_CONTROLLER = HealthStatusController(
    state=STATE,
    patchbay_path=PATCHBAY_PATH,
    patchbay_runtime_path=PATCHBAY_RUNTIME_PATH,
    simulation_path=SIMULATION_PATH,
    status_path=STATUS_PATH,
    staged_path=STAGED_PATH,
    filter_catalog=FILTER_CATALOG,
    simulation_enabled_fn=simulation_enabled,
    simulation_state_fn=simulation_state,
    default_simulation_state_fn=default_simulation_state,
    save_simulation_state_fn=save_simulation_state,
    capabilities_fn=STATE.capabilities,
    devices_fn=STATE.devices,
    advisor_fn=STATE.advisor,
    safety_fn=STATE.safety,
    profiles_fn=STATE.profiles,
    config_fn=STATE.config,
    analyzer_fn=STATE.analyzer,
    components_fn=STATE.components,
    cpu_benchmark_report_fn=cpu_benchmark_report,
    phase5_snapshot_fn=phase5_snapshot,
)

VIRTUAL_DAC_LAB_CONTROLLER = VirtualDacLabController(
    lab_service=LAB_SERVICE,
    physical_patchbay_path=PHYSICAL_PATCHBAY_PATH,
)

PATCHBAY_CONTROLLER = PatchbayController(
    patchbay_path=PATCHBAY_PATH,
    patchbay_runtime_path=PATCHBAY_RUNTIME_PATH,
    physical_patchbay_path=PHYSICAL_PATCHBAY_PATH,
    devices_fn=STATE.devices,
    simulation_enabled_fn=simulation_enabled,
    config_write_lock=CONFIG_WRITE_LOCK,
    lab_workspace=LAB_SERVICE.root,
)

CONFIG_APPLY_CONTROLLER = ConfigApplyController(
    staged_path=STAGED_PATH,
    filter_catalog=FILTER_CATALOG,
    allowed_modulators=ALLOWED_MODULATORS,
    builtin_eq_profiles=BUILTIN_EQ_PROFILES,
    simulation_enabled_fn=simulation_enabled,
    resolve_audio_endpoint_fn=resolve_audio_endpoint,
    imported_components_fn=imported_components,
    persist_staged_patch_fn=persist_staged_patch,
    engine_control_helper_path=ENGINE_CONTROL_HELPER,
    service_name=SERVICE_NAME,
    safety_fn=STATE.safety,
    active_lab_jobs_fn=LAB_SERVICE.active_jobs,
    load_json_fn=load_json,
    parse_config_fn=parse_config,
    canonical_profile_fn=canonical_profile,
    pcm_precision_supported_fn=pcm_precision_supported,
    config_write_lock=CONFIG_WRITE_LOCK,
    scheduler_status_fn=lambda: load_json(STATUS_PATH, {}),
)
CONTROL_CONTROLLER = ControlController(STATUS_PATH, CONTROL_PATH, FILTER_CATALOG, CONTROL_LOCK, read_text, load_json)


def _mc_listener_current():
    """(applied_mc_block|None, applied_rate|None) from staged/applied config."""
    staged = load_json(STAGED_PATH, {}) or {}
    applied = isinstance(staged, dict) and staged.get("state") == "applied"
    mc = staged.get("mc") if applied and isinstance(staged.get("mc"), dict) else None
    raw_rate = staged.get("capture_rate") if applied else None
    if raw_rate is None:
        raw_rate = parse_config().get("capture_rate")
    try:
        rate = int(raw_rate) if raw_rate is not None else None
    except (TypeError, ValueError):
        rate = None
    if mc is not None and mc.get("sample_rate") is not None:
        try:
            rate = int(mc["sample_rate"])
        except (TypeError, ValueError):
            pass
    return mc, rate


def _mc_listener_guardian(plan):
    """Guardian gate on the candidate ONLY: playback+capture format checks
    vs real device probe. The full advise report is intentionally not used
    (its mc-engine-branch check is permanently needs-verification)."""
    config = parse_config()
    staged = load_json(STAGED_PATH, {}) or {}
    if isinstance(staged, dict) and staged.get("state") == "applied":
        config.update({k: v for k, v in staged.items() if isinstance(k, str)})
    if plan["kind"] == "mc":
        config["mc"] = plan["mc"]
        config["capture_rate"] = plan["mc"].get("sample_rate")
        formats = required_mc_formats(config)
        if formats is None:
            return [{"id": "playback-format", "state": "incompatible"},
                    {"id": "capture-format", "state": "incompatible"}]
        playback, capture = formats
    else:  # stereo plan
        config.pop("mc", None)
        config["capture_rate"] = plan["capture_rate"]
        playback = required_playback_format(config)
        capture = required_capture_format(config)
    return [
        _format_guardian_check("playback-format", playback,
                               probed_device_capabilities(config, "playback"), "Playback"),
        _format_guardian_check("capture-format", capture,
                               probed_device_capabilities(config, "capture"), "Capture"),
    ]


def _mc_listener_run(action):
    code, payload, _ = CONFIG_APPLY_CONTROLLER._run_engine_helper(action)
    return code == 200 and bool((payload or {}).get("ok")), payload


def _mc_listener_apply(plan):
    """Auto-apply a Guardian-approved geometry (AV-receiver behaviour).

    Order is fail-closed: persist staged candidate -> Safety on the
    effective staged config -> STOP engines -> broker apply-staged ->
    START the correct engine (MC for >=3ch, frozen stereo for 2ch).
    Any failure before STOP leaves the running engine untouched.
    """
    if simulation_enabled():
        return False, "sandbox virtuale: listener annullato"
    if plan["kind"] == "mc":
        patch = {"mc": plan["mc"], "capture_rate": plan["mc"].get("sample_rate")}
    else:
        patch = {"mc": None, "capture_rate": plan["capture_rate"]}
    saved, in_sim, error = persist_staged_patch(patch)
    if error or saved is None:
        return False, f"persist staged rifiutato: {error}"
    if in_sim:
        return False, "sandbox virtuale: listener annullato"
    safety = STATE.safety()
    if not safety.get("can_start"):
        blockers = "; ".join(safety.get("blockers") or []) or "Safety Interlock"
        return False, f"Safety pre-STOP blocca la nuova geometria: {blockers}"
    for action in ("stop", "mc-stop"):
        ok, payload = _mc_listener_run(action)
        if not ok:
            return False, f"helper {action} rifiutato: {(payload or {}).get('error') or payload}"
    ok, payload = _mc_listener_run("apply-staged")
    if not ok:
        return False, f"broker apply-staged rifiutato: {(payload or {}).get('error') or payload}"
    start_action = "mc-start" if plan["kind"] == "mc" else "start"
    ok, payload = _mc_listener_run(start_action)
    if not ok:
        return False, f"avvio {start_action} rifiutato: {(payload or {}).get('error') or payload}"
    notes = "; ".join(plan.get("notes") or [])
    detail = f"geometria applicata via {start_action}" + (f" ({notes})" if notes else "")
    return True, detail


def _mc_listener_essence():
    """Essence probe for the watcher (MC-DEC-01), fail-closed and inert
    by default: without an explicitly configured non-realtime sample
    source (CHRONAURA_MC_ESSENCE_TAP=1) no words are fabricated and the
    watcher keeps the container-geometry behaviour. The Control Plane
    never opens a capture PCM for probing."""
    if os.environ.get("CHRONAURA_MC_ESSENCE_TAP", "0") != "1":
        return None
    source = os.environ.get("CHRONAURA_MC_ESSENCE_WORDS_PATH", "")
    if not source:
        return (None, "tap essenza attivo ma CHRONAURA_MC_ESSENCE_WORDS_PATH non configurato")
    try:
        raw = Path(source).read_bytes()
        if len(raw) % 2:
            return (None, "file parole essenza con lunghezza dispari")
        words = struct.unpack("<%dH" % (len(raw) // 2), raw)
    except OSError as exc:
        return (None, f"file parole essenza illeggibile: {exc}")
    return probe_sample_words(words)


def _mc_input_stream_snapshot():
    """Normalized detected-input contract for the GUI autoscan (MC-GUI-01).

    Read-only and fail-closed: essence probe (MC-DEC-01) first, then the
    concrete capture-stream geometry, then -- only while the virtual
    Sandbox is enabled -- an explicitly declared simulated geometry
    (CHRONAURA_MC_SIM_INPUT, format ``[codec:]channels@rate_hz``). Never
    deduces geometry from a device name; without evidence the GUI stays on
    the honest no-signal declaration. The watcher's cached essence is used
    when available; otherwise the essence tap is consulted on demand.
    """
    essence = MC_INPUT_WATCHER._last_essence
    if essence is None:
        raw = _mc_listener_essence()  # None when the tap is off (inert)
        geo, reason = raw if isinstance(raw, tuple) and len(raw) == 2 else (None, None)
        essence = dict(geo) if geo is not None else ({"reason": reason} if reason else None)
    observed = None
    if not simulation_enabled() and platform.system() != "Windows":
        observed = read_capture_stream_facts(parse_config())
    simulated = None
    if simulation_enabled():
        geo, reason = parse_simulated_geometry(os.environ.get("CHRONAURA_MC_SIM_INPUT", ""))
        simulated = dict(geo) if geo is not None else ({"reason": reason} if reason else None)
    return build_input_stream(observed=observed, essence=essence, simulated=simulated)


def _mc_listener_observe():
    if simulation_enabled() or platform.system() == "Windows":
        return None
    return read_capture_stream_facts(parse_config())


MC_LISTENER_ENABLED = os.environ.get("CHRONAURA_MC_LISTENER", "0") == "1"
MC_INPUT_WATCHER = McInputWatcher(
    observe_fn=_mc_listener_observe,
    essence_fn=_mc_listener_essence,
    current_fn=_mc_listener_current,
    guardian_fn=_mc_listener_guardian,
    apply_fn=_mc_listener_apply,
    poll_s=float(os.environ.get("CHRONAURA_MC_LISTENER_POLL_S", "2") or 2),
    stable_polls=int(os.environ.get("CHRONAURA_MC_LISTENER_STABLE_POLLS", "3") or 3),
    cooldown_s=float(os.environ.get("CHRONAURA_MC_LISTENER_COOLDOWN_S", "10") or 10),
    enabled=MC_LISTENER_ENABLED,
)
COMPONENTS_CONTROLLER = ComponentsController(LAB_WORKSPACE, imported_components, import_candidate, import_official_package, qualify_component, promote_official, capture_hardware_target, load_target, save_target, developer_authorized, start_cpu_benchmark, start_phase5_campaign, simulation_enabled, FILTER_CATALOG, simulation_state, load_json, STAGED_PATH, parse_config, persist_staged_patch, SIM_DEFAULT_CONFIG)


class Handler(BaseHTTPRequestHandler):
    server_version = "ChronAuraStudio/2.3"

    def log_message(self, fmt, *args):
        if os.environ.get("CHRONAURA_STUDIO_ACCESS_LOG") == "1":
            super().log_message(fmt, *args)

    def _send(self, code: int, payload, content_type="application/json; charset=utf-8"):
        body = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type or "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def _json_body(self, max_bytes=8192):
        if hasattr(self, "_cached_body"):
            return self._cached_body
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._cached_body = None
            return None
        if length <= 0 or length > max_bytes:
            self._cached_body = None
            return None
        try:
            value = loads_strict(self.rfile.read(length), max_bytes=max_bytes)
            self._cached_body = value if isinstance(value, dict) else None
            return self._cached_body
        except (ValueError, UnicodeDecodeError, StrictJSONError):
            self._cached_body = None
            return None

    def _authorize_request(self):
        if not LAN_MODE and not LAN_TRUSTED_MODE:
            return True
        try:
            peer = ipaddress.ip_address(self.client_address[0].split("%", 1)[0])
        except (ValueError, IndexError):
            self._send(403, {"error": "indirizzo client non valido"})
            return False
        if not (peer.is_private or peer.is_loopback):
            self._send(403, {"error": "ChronAura Studio è accessibile soltanto dalla rete privata locale"})
            return False
        if self.command in ("POST", "PUT", "DELETE"):
            origin = self.headers.get("Origin", "")
            if not origin:
                self._send(403, {"error": "header Origin obbligatorio per le modifiche da LAN"})
                return False
            from urllib.parse import urlsplit
            parsed = urlsplit(origin)
            allowed_scheme = "https" if LAN_MODE else "http"
            if parsed.scheme != allowed_scheme or parsed.netloc.lower() != self.headers.get("Host", "").lower():
                self._send(403, {"error": "richiesta cross-origin rifiutata"})
                return False
            if self.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"):
                self._send(403, {"error": "richiesta cross-site rifiutata"})
                return False
        if LAN_TRUSTED_MODE and not LAN_MODE:
            return True
        try:
            line = AUTH_FILE.read_text(encoding="utf-8").strip()
            username_expected, stored = line.split(":", 1)
            scheme, rounds, salt_hex, digest_hex = stored.split("$")
            if scheme != "pbkdf2_sha256":
                raise ValueError("schema credenziali non valido")
            rounds_i = int(rounds)
            salt = bytes.fromhex(salt_hex)
            expected_digest = bytes.fromhex(digest_hex)
            if not (100000 <= rounds_i <= 1000000) or len(expected_digest) != 32 or len(salt) < 16:
                raise ValueError("parametri credenziali non validi")
        except (OSError, ValueError):
            self._send(503, {"error": "autenticazione LAN non configurata correttamente"})
            return False
        valid = False
        header = self.headers.get("Authorization", "")
        if header.startswith("Basic "):
            try:
                decoded = base64.b64decode(header[6:], validate=True).decode("utf-8")
                username, password = decoded.split(":", 1)
                supplied = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, rounds_i, dklen=32)
                valid = hmac.compare_digest(username, username_expected) and hmac.compare_digest(supplied, expected_digest)
            except (ValueError, UnicodeDecodeError, binascii.Error):
                valid = False
        if not valid:
            body = b'{"error":"autenticazione richiesta"}'
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="ChronAura Studio", charset="UTF-8"')
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)
            return False
        return True

    def do_GET(self):
        if not self._authorize_request():
            return
        path = urlparse(self.path).path
        result = PATCHBAY_CONTROLLER.handle_get(path)
        if result is not None:
            code, payload, content_type = result
            return self._send(code, payload, content_type)
        if path == "/api/v1/test-observer":
            try:
                return self._send(200, observer_snapshot())
            except TestObserverError:
                return self._send(503, {"error": "Dati Test & Qualifica non disponibili o non validi."})
            except OSError:
                return self._send(503, {"error": "Impossibile leggere i report Test & Qualifica."})
        if path == "/api/v1/mc-listener":
            # Read-only watcher snapshot (MC-GUI-01/MC-DEC-01): candidate,
            # last essence probe, bounded event history and the normalized
            # detected inputStream consumed by the GUI autoscan. No action.
            return self._send(200, {"ok": True, "listener": MC_INPUT_WATCHER.snapshot(),
                                    "inputStream": _mc_input_stream_snapshot()})
        result = VIRTUAL_DAC_LAB_CONTROLLER.handle_get(path)
        if result is not None:
            code, payload, content_type = result
            if content_type in ("audio/wav", "application/zip"):
                self.send_response(code)
                self.send_header("Content-Type", content_type)
                filename = path.rsplit("/", 1)[-1]
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
                self.send_header("Content-Length", str(len(payload)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(payload)
                return
            if content_type == "text/plain; charset=utf-8":
                return self._send(code, payload, content_type)
            return self._send(code, payload, content_type)
        result = HEALTH_STATUS_CONTROLLER.handle_get(path)
        if result is not None:
            code, payload, content_type = result
            return self._send(code, payload, content_type)
        static_files = {
            "/": ("index.html", "text/html; charset=utf-8"),
            "/index.html": ("index.html", "text/html; charset=utf-8"),
            "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json; charset=utf-8"),
            "/sw.js": ("sw.js", "application/javascript; charset=utf-8"),
            "/icon.svg": ("icon.svg", "image/svg+xml; charset=utf-8"),
            "/assets/css/studio.css": ("assets/css/studio.css", "text/css; charset=utf-8"),
            "/assets/js/studio.js": ("assets/js/studio.js", "application/javascript; charset=utf-8"),
            "/assets/js/hud.js": ("assets/js/hud.js", "application/javascript; charset=utf-8"),
            "/assets/js/endpoint_model.js": ("assets/js/endpoint_model.js", "application/javascript; charset=utf-8"),
            "/assets/js/physical_patchbay.js": ("assets/js/physical_patchbay.js", "application/javascript; charset=utf-8"),
            "/assets/js/player_home.js": ("assets/js/player_home.js", "application/javascript; charset=utf-8"),
            "/assets/js/channel_mapper.js": ("assets/js/channel_mapper.js", "application/javascript; charset=utf-8"),
        }
        if path == "/studio-ca.crt":
            try:
                return self._send(200, TLS_CA_CERT_FILE.read_bytes(), "application/x-x509-ca-cert")
            except OSError:
                return self._send(404, {"error": "certificato CA non disponibile"})
        if path in static_files:
            filename, mime = static_files[path]
            try:
                return self._send(200, (HERE / filename).read_bytes(), mime)
            except OSError:
                return self._send(404, {"error": "asset Studio non trovato"})
        return self._send(404, {"error": "endpoint non trovato"})

    def do_PUT(self):
        if not self._authorize_request():
            return
        request_path = urlparse(self.path).path
        if request_path == "/api/v1/simulation":
            body = self._json_body()
            if body is None or set(body) - {"enabled", "reset"}:
                return self._send(400, {"error": "inviare enabled boolean e, opzionalmente, reset boolean"})
            if "enabled" not in body or not isinstance(body.get("enabled"), bool) or ("reset" in body and not isinstance(body.get("reset"), bool)):
                return self._send(400, {"error": "enabled e reset devono essere booleani"})
            with CONFIG_WRITE_LOCK:
                current = simulation_state()
                if body.get("reset"):
                    current = default_simulation_state(enabled=body["enabled"])
                else:
                    current["enabled"] = body["enabled"]
                saved = save_simulation_state(SIMULATION_PATH, current)
                if not saved["enabled"]:
                    stop_virtual_graph(PATCHBAY_RUNTIME_PATH)
                    simulation_engine_command("route", {"apply": False}, LAB_SERVICE.root, {})
                    simulation_engine_command("stop", {}, LAB_SERVICE.root, {})
            return self._send(200, {"ok": True, "simulation": saved, "real_config_untouched": True, "engine_actions_blocked": saved["enabled"]})
        result = PATCHBAY_CONTROLLER.handle_put(request_path, self._json_body())
        if result is not None:
            code, payload, content_type = result
            return self._send(code, payload, content_type)
        result = CONFIG_APPLY_CONTROLLER.handle_put(request_path, self._json_body())
        if result is not None:
            code, payload, content_type = result
            return self._send(code, payload, content_type)

        if request_path != "/api/v1/config/staged":
            return self._send(404, {"error": "endpoint non trovato"})

    def do_POST(self):
        if not self._authorize_request():
            return
        path = urlparse(self.path).path
        if path.startswith("/api/v1/simulation/engine/"):
            if not simulation_enabled():
                return self._send(409, {"error": "Engine simulato disponibile soltanto con Sandbox virtuale attivo", "native_engine_touched": False})
            action = path.rsplit("/", 1)[-1]
            body = self._json_body()
            if body is None:
                return self._send(400, {"error": "JSON non valido"})
            try:
                result = simulation_engine_command(action, body, LAB_SERVICE.root,
                                                   load_patchbay_runtime(PATCHBAY_RUNTIME_PATH))
                return self._send(200, {"ok": True, "session": result, "simulation_only": True,
                                        "native_engine_touched": False, "audio_device_opened": False})
            except ValueError as exc:
                return self._send(409, {"error": str(exc), "native_engine_touched": False})
            except (OSError, RuntimeError) as exc:
                return self._send(422, {"error": str(exc), "native_engine_touched": False})
        if simulation_enabled() and path in (
            "/api/v1/config/apply", "/api/v1/engine/start", "/api/v1/engine/stop",
            "/api/v1/engine/restart", "/api/v1/control", "/api/v1/analyzer/mode",
        ):
            if path in ("/api/v1/engine/start", "/api/v1/engine/restart"):
                lab_jobs = LAB_SERVICE.active_jobs()
                if lab_jobs:
                    verb = "avvio" if path.endswith("/start") else "riavvio"
                    return self._send(409, {"error": f"{verb} Engine bloccato: Virtual DAC Lab Worker attivo",
                                            "lab_jobs_active": len(lab_jobs), "engine_untouched": True, "simulation": True})
            return self._send(409, {"error": "operazione disabilitata: Sandbox virtuale attivo", "engine_untouched": True, "simulation": True})
        result = PATCHBAY_CONTROLLER.handle_post(path, self._json_body())
        if result is not None:
            code, payload, content_type = result
            return self._send(code, payload, content_type or "application/json; charset=utf-8")
        result = COMPONENTS_CONTROLLER.handle_post(path, self._json_body(), self.headers)
        if result is not None:
            code, payload, content_type = result
            return self._send(code, payload, content_type or "application/json; charset=utf-8")
        result = CONTROL_CONTROLLER.handle_post(path, self._json_body())
        if result is not None:
            code, payload, content_type = result
            return self._send(code, payload, content_type or "application/json; charset=utf-8")
        if path == "/api/v1/phase5/run":
            body = self._json_body()
            if body != {}:
                return self._send(400, {"error": "la campagna Phase 5 non accetta parametri dal client"})
            if not simulation_enabled():
                return self._send(409, {"error": "la campagna Phase 5 è consentita soltanto con Sandbox virtuale attivo", "engine_untouched": True})
            result = start_phase5_campaign()
            return self._send(202 if result.get("state") == "running" else 200,
                              {"ok": True, "campaign": result, "sandbox_only": True, "native_engine_touched": False})
        result = VIRTUAL_DAC_LAB_CONTROLLER.handle_post(path, self._json_body(max_bytes=15_000_000 if path == "/api/v1/virtual-dac-lab/sources/upload" else 1_700_000))
        if result is not None:
            code, payload, content_type = result
            return self._send(code, payload, content_type or "application/json; charset=utf-8")






        result = CONFIG_APPLY_CONTROLLER.handle_post(path, self._json_body())
        if result is not None:
            code, payload, content_type = result
            return self._send(code, payload, content_type or "application/json; charset=utf-8")
        return self._send(404, {"error": "endpoint non trovato"})


def main():
    host = os.environ.get("CHRONAURA_STUDIO_HOST", "127.0.0.1")
    port = int(os.environ.get("CHRONAURA_STUDIO_PORT", "8073"))
    lan_requested = host not in ("127.0.0.1", "::1", "localhost")
    if lan_requested and not LAN_MODE and not LAN_TRUSTED_MODE:
        raise SystemExit("Accesso LAN rifiutato: attivare CHRONAURA_STUDIO_LAN_MODE (TLS+autenticazione) oppure CHRONAURA_STUDIO_LAN_TRUSTED=1 per LAN chiusa fidata.")
    server = ThreadingHTTPServer((host, port), Handler)
    scheme = "http"
    if lan_requested and LAN_MODE:
        if not AUTH_FILE.is_file() or not TLS_CERT_FILE.is_file() or not TLS_KEY_FILE.is_file():
            server.server_close()
            raise SystemExit("Accesso LAN fail-closed: credenziali o certificato TLS mancanti.")
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(certfile=str(TLS_CERT_FILE), keyfile=str(TLS_KEY_FILE))
        server.socket = context.wrap_socket(server.socket, server_side=True)
        scheme = "https"
    if MC_LISTENER_ENABLED and not simulation_enabled():
        MC_INPUT_WATCHER.start()
        print("MC input listener attivo (auto-switch su cambio contenitore TV)")
    print(f"ChronAura Studio 2.3 RC · {scheme}://{host}:{port} · control API v1")
    print(f"Config workspace: {CONFIG_PATH}")
    print(f"Status engine: {STATUS_PATH}")
    try:
        if cpu_benchmark_report().get("state") == "not-run":
            threading.Thread(target=start_cpu_benchmark, name="cpu-benchmark-first-run", daemon=True).start()
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
