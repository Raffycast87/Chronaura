#!/usr/bin/env python3
"""Fail-closed hardware target and developer qualification policy.

No uploaded artifact is trusted because of metadata supplied by its creator.
Runtime eligibility is granted only after a developer-authorized local
qualification report is bound to the configured target fingerprint.
"""
from __future__ import annotations
import hashlib
import hmac
import json
import os
import platform
import re
import subprocess
from pathlib import Path
from platform_paths import user_data_dir
from datetime import datetime, timezone

SCHEMA = "chronaura-hardware-target/1"
REPORT_SCHEMA = "chronaura-component-qualification/1"
TARGET_PATH = Path(os.environ.get(
    "CHRONAURA_HARDWARE_TARGET",
    user_data_dir() / "hardware-target.json",
))
DEVELOPER_TOKEN = os.environ.get("CHRONAURA_DEVELOPER_TOKEN", "")
REQUIRED_CHECKS = {
    "artifact_integrity", "math_validation", "target_build", "dsp_regression",
    "runtime_endurance", "xrun_recovery", "cpu_deadline", "safety_preflight",
}


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _read(path):
    try:
        return Path(path).read_text(errors="replace")
    except OSError:
        return ""


def _cpu_facts():
    if platform.system() == "Windows":
        # Python stdlib cannot safely enumerate x86 ISA bits on Windows. Unknown is
        # deliberately represented as null, never as a false hardware capability.
        return {"model": platform.processor() or "unknown", "architecture": platform.machine().lower(),
                "isa": {"sse2": None, "sse4.1": None, "sse4.2": None, "avx": None, "avx2": None, "fma": None},
                "logical_cpus": os.cpu_count() or 1, "physical_cores": None,
                "isa_probe": "not_available_in_python_stdlib"}
    raw = _read("/proc/cpuinfo")
    model = next((x.split(":", 1)[1].strip() for x in raw.splitlines()
                  if x.lower().startswith("model name")), platform.processor() or "unknown")
    flags = set()
    for line in raw.splitlines():
        if line.lower().startswith("flags") or line.lower().startswith("features"):
            flags.update(line.split(":", 1)[1].split())
            break
    isa = {name: token in flags for name, token in {
        "sse2": "sse2", "sse4.1": "sse4_1", "sse4.2": "sse4_2",
        "avx": "avx", "avx2": "avx2", "fma": "fma",
    }.items()}
    logical = os.cpu_count() or 1
    # Count unique (physical id, core id) pairs; never infer physical cores from logical CPUs.
    pairs = set()
    current = {}
    for line in raw.splitlines() + [""]:
        if not line.strip():
            if "physical id" in current and "core id" in current:
                pairs.add((current["physical id"], current["core id"]))
            current = {}
        elif ":" in line:
            k, v = line.split(":", 1)
            if k.strip() in ("physical id", "core id"):
                current[k.strip()] = v.strip()
    physical = len(pairs) or None
    return {"model": model, "architecture": platform.machine().lower(), "isa": isa,
            "logical_cpus": logical, "physical_cores": physical}


def _memory_facts():
    if platform.system() == "Windows":
        try:
            import ctypes
            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            state = MEMORYSTATUSEX(); state.dwLength = ctypes.sizeof(state)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(state)):
                return int(state.ullTotalPhys)
        except (AttributeError, OSError, ImportError):
            return None
    raw = _read("/proc/meminfo")
    for line in raw.splitlines():
        if line.startswith("MemTotal:"):
            try:
                return int(line.split()[1]) * 1024
            except (ValueError, IndexError):
                pass
    return None


def _audio_facts():
    if platform.system() == "Windows":
        return {"backend": "windows", "alsa_cards_sha256": None, "alsa_cards_present": None,
                "device_enumeration": "not_implemented", "note": "WASAPI/ASIO enumeration is not yet connected to Studio; no device capability is inferred."}
    cards = _read("/proc/asound/cards").strip()
    return {"alsa_cards_sha256": hashlib.sha256(cards.encode()).hexdigest() if cards else None,
            "alsa_cards_present": bool(cards)}


def _canonical_fingerprint_payload(profile):
    cpu = profile.get("cpu", {})
    return {
        "architecture": cpu.get("architecture"), "model": cpu.get("model"),
        "isa": cpu.get("isa", {}), "physical_cores": cpu.get("physical_cores"),
        "logical_cpus": cpu.get("logical_cpus"),
        "memory_total_bytes": profile.get("memory_total_bytes"),
        "kernel": profile.get("kernel"), "system": profile.get("system"),
        "audio": profile.get("audio", {}),
    }


def fingerprint(profile):
    payload = json.dumps(_canonical_fingerprint_payload(profile), sort_keys=True,
                         separators=(",", ":"), ensure_ascii=True).encode()
    return hashlib.sha256(payload).hexdigest()


def capture_hardware_target(label="ChronAura target"):
    profile = {
        "schema": SCHEMA, "label": str(label)[:80], "captured_at": utc_now(),
        "cpu": _cpu_facts(), "memory_total_bytes": _memory_facts(),
        "kernel": platform.release(), "system": platform.system(),
        "audio": _audio_facts(),
        "policy": "A captured identity is not a qualification; each component needs a separate local test report.",
    }
    profile["fingerprint"] = fingerprint(profile)
    return profile


def load_target(path=None):
    p = Path(path or TARGET_PATH)
    try:
        obj = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(obj, dict) or obj.get("schema") != SCHEMA:
            return None
        expected = fingerprint(obj)
        return obj if hmac.compare_digest(str(obj.get("fingerprint", "")), expected) else None
    except (OSError, ValueError, TypeError):
        return None


def save_target(profile, path=None):
    if not isinstance(profile, dict) or profile.get("schema") != SCHEMA:
        raise ValueError("profilo hardware non valido")
    if profile.get("fingerprint") != fingerprint(profile):
        raise ValueError("fingerprint hardware non coerente")
    p = Path(path or TARGET_PATH)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(profile, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, p)
    return profile


def developer_authorized(token):
    expected = DEVELOPER_TOKEN
    return bool(expected and isinstance(token, str) and hmac.compare_digest(token, expected))


def validate_qualification_report(report, component_sha256, target_profile):
    """Validate the required evidence envelope; missing evidence always blocks."""
    blockers = []
    if not isinstance(report, dict) or report.get("schema") != REPORT_SCHEMA:
        return {"state": "invalid-report", "eligible": False, "blockers": ["schema report non valido"]}
    if not target_profile:
        blockers.append("profilo hardware di riferimento non configurato o non valido")
    else:
        if report.get("target_fingerprint") != target_profile.get("fingerprint"):
            blockers.append("report generato su hardware diverso dal target locale")
    if report.get("component_sha256") != component_sha256:
        blockers.append("hash del componente diverso da quello qualificato")
    if report.get("hardware_run") is not True:
        blockers.append("qualifica hardware reale non attestata")
    checks = report.get("checks")
    if not isinstance(checks, dict):
        blockers.append("risultati dei test mancanti")
        checks = {}
    for name in sorted(REQUIRED_CHECKS):
        if checks.get(name) != "pass":
            blockers.append(f"test obbligatorio non superato: {name}")
    bench = report.get("benchmark")
    if not isinstance(bench, dict):
        blockers.append("benchmark realtime mancante")
    else:
        try:
            p99 = float(bench["p99_block_ms"])
            budget = float(bench["dsp_budget_ms"])
            runs = int(bench["runs"])
            xruns = int(bench["xruns"])
            margin = budget / p99 if p99 > 0 else 0
            if runs < 1000: blockers.append("benchmark: meno di 1000 blocchi")
            if xruns != 0: blockers.append("benchmark: XRUN rilevati")
            if p99 <= 0 or budget <= 0 or margin < 1.5: blockers.append("benchmark: margine realtime inferiore a 1,5×")
            if bench.get("target_fingerprint") != (target_profile or {}).get("fingerprint"):
                blockers.append("benchmark non legato al target hardware")
        except (KeyError, TypeError, ValueError, ZeroDivisionError):
            blockers.append("campi benchmark non validi")
    chain = report.get("audio_chain")
    required_chain = ("capture_device", "playback_device", "capture_format", "playback_format", "sample_rate", "output_mode")
    if not isinstance(chain, dict) or chain.get("verified") is not True or any(not chain.get(k) for k in required_chain):
        blockers.append("catena audio reale non identificata e verificata completamente")
    if not report.get("engine_build_id"):
        blockers.append("build engine non identificata")
    if not report.get("test_suite_sha256") or not re.fullmatch(r"[0-9a-f]{64}", str(report.get("test_suite_sha256"))):
        blockers.append("digest della suite di test mancante o non valido")
    return {"state": "runtime-qualified" if not blockers else "needs-verification",
            "eligible": not blockers, "blockers": blockers,
            "target_fingerprint": (target_profile or {}).get("fingerprint"),
            "qualified_at": utc_now() if not blockers else None}
