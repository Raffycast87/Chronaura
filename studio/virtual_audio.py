"""Deterministic virtual audio inventory for Studio UI testing.

This module never opens or probes an audio device. Its endpoint IDs use a
separate ``sim:`` namespace and are only exposed when the explicit Studio
simulation sandbox is enabled.
"""
from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from strict_json import read_json_file, StrictJSONError

SCHEMA = "chronaura-studio-simulation/1"

DEFAULT_CONFIG: dict[str, Any] = {
    "capture_match": "SIM-XFI-HD",
    "capture_dev": 0,
    "playback_match": "SIM-TOPPING-E30",
    "playback_dev": 0,
    "path_mode": "fir",
    "output_mode": "pcm",
    "filter": "x8_lin_1024.caf",
    "dsd_modulator": "ca.ref.05",
    "eq": "off",
    "gain_db": -6.0,
    "drift": True,
    "bits": 24,
    "pcm_container_bits": 32,
    "dither": True,  # legacy boolean retained for old saved Sandbox sessions
    "dither_mode": "tpdf",
    "eq_auto_headroom": True,
    "capture_rate": 44100,
    "direct_eq": "off",
    "direct_asrc": False,
    "direct_clock_monitor": True,
    "pcm_direct_bits": 24,
}

# Each endpoint is deliberately a selectable *model*, not an audio stream.
_ENDPOINTS = (
    {
        "card_id": "SIM-XFI-HD", "card_name": "Virtual Sound Blaster X-Fi HD",
        "driver": "SIM-ALSA", "device_index": 0,
        "id": "sim:input:xfi-hd-optical", "description": "Optical S/PDIF capture · stereo · 44.1 / 48 / 96 kHz",
        "directions": ["capture"], "rates": [44100, 48000, 96000], "channels": 2,
        "formats": ["S32_LE"], "valid_bits": [16, 24], "channel_counts": [2],
        "format": "S32_LE", "default": True,
    },
    {
        "card_id": "SIM-USB-CAPTURE", "card_name": "Virtual USB Audio Capture",
        "driver": "SIM-ALSA", "device_index": 0,
        "id": "sim:input:usb-capture", "description": "USB line input · stereo · 44.1 / 48 / 96 / 192 kHz",
        "directions": ["capture"], "rates": [44100, 48000, 96000, 192000], "channels": 2,
        "formats": ["S16_LE", "S24_3LE", "S32_LE"], "valid_bits": [16, 24, 32], "channel_counts": [2],
        "format": "S32_LE", "default": False,
    },
    {
        "card_id": "SIM-LOOPBACK", "card_name": "Virtual ALSA Loopback",
        "driver": "SIM-ALSA", "device_index": 0,
        "id": "sim:loopback:capture", "description": "Loopback capture · stereo · 44.1–192 kHz",
        "directions": ["capture"], "rates": [44100, 48000, 88200, 96000, 176400, 192000], "channels": 2,
        "formats": ["S16_LE", "S24_3LE", "S32_LE"], "valid_bits": [16, 24, 32], "channel_counts": [2],
        "format": "S32_LE", "default": False,
    },
    {
        "card_id": "SIM-TOPPING-E30", "card_name": "Virtual Topping E30 USB DAC",
        "driver": "SIM-ALSA", "device_index": 0,
        "id": "sim:output:topping-e30-usb", "description": "USB DAC · stereo · PCM 44.1–192 kHz · DoP profile model",
        "directions": ["playback"], "rates": [44100, 48000, 88200, 96000, 176400, 192000], "channels": 2,
        "formats": ["S16_LE", "S24_3LE", "S32_LE"], "valid_bits": [16, 24, 32], "channel_counts": [2],
        "format": "S32_LE", "default": True,
    },
    {
        "card_id": "SIM-USB-DAC", "card_name": "Virtual Generic USB DAC",
        "driver": "SIM-ALSA", "device_index": 0,
        "id": "sim:output:generic-usb-dac", "description": "USB DAC · stereo · 44.1 / 48 / 96 kHz",
        "directions": ["playback"], "rates": [44100, 48000, 96000], "channels": 2,
        "formats": ["S16_LE", "S24_3LE", "S32_LE"], "valid_bits": [16, 24, 32], "channel_counts": [2],
        "format": "S32_LE", "default": False,
    },
    {
        "card_id": "SIM-HDMI", "card_name": "Virtual HDMI Audio",
        "driver": "SIM-ALSA", "device_index": 0,
        "id": "sim:output:hdmi", "description": "HDMI playback · stereo / 8 channels · 48 / 96 kHz",
        "directions": ["playback"], "rates": [48000, 96000], "channels": 8,
        "formats": ["S16_LE", "S24_3LE", "S32_LE"], "valid_bits": [16, 24, 32], "channel_counts": [2, 8],
        "format": "S32_LE", "default": False,
    },
    {
        "card_id": "SIM-LOOPBACK", "card_name": "Virtual ALSA Loopback",
        "driver": "SIM-ALSA", "device_index": 1,
        "id": "sim:loopback:playback", "description": "Loopback playback · stereo · 44.1–192 kHz",
        "directions": ["playback"], "rates": [44100, 48000, 88200, 96000, 176400, 192000], "channels": 2,
        "formats": ["S16_LE", "S24_3LE", "S32_LE"], "valid_bits": [16, 24, 32], "channel_counts": [2],
        "format": "S32_LE", "default": False,
    },
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def default_state(*, enabled: bool = False) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "enabled": bool(enabled),
        "config": dict(DEFAULT_CONFIG),
        "updated_at": _utc_now(),
        "revision": 0,
    }


def load_state(path: str | Path) -> dict[str, Any]:
    """Load the user's sandbox state; corrupt files fail closed to disabled."""
    try:
        payload = read_json_file(path, max_bytes=262_144)
    except (OSError, ValueError, StrictJSONError):
        return default_state()
    if not isinstance(payload, dict) or payload.get("schema") != SCHEMA:
        return default_state()
    enabled = payload.get("enabled")
    config = payload.get("config")
    if not isinstance(enabled, bool) or not isinstance(config, dict):
        return default_state()
    merged = dict(DEFAULT_CONFIG)
    # Accept only the keys Studio itself knows how to stage.
    for key in DEFAULT_CONFIG:
        if key in config:
            merged[key] = config[key]
    return {
        "schema": SCHEMA,
        "enabled": enabled,
        "config": merged,
        "updated_at": str(payload.get("updated_at") or _utc_now()),
        "revision": int(payload.get("revision", 0)) if isinstance(payload.get("revision", 0), int) else 0,
    }


def save_state(path: str | Path, payload: dict[str, Any]) -> dict[str, Any]:
    """Atomically persist one bounded state document in the destination directory."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    safe = {
        "schema": SCHEMA,
        "enabled": bool(payload.get("enabled", False)),
        "config": {**DEFAULT_CONFIG, **{k: v for k, v in (payload.get("config") or {}).items() if k in DEFAULT_CONFIG}},
        "updated_at": _utc_now(),
        "revision": int(payload.get("revision", 0)) + 1,
    }
    fd, temporary = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(safe, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
        try:
            directory_fd = os.open(target.parent, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        except OSError:
            pass
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
    return safe


def virtual_inventory(config: dict[str, Any] | None = None,
                      staged: dict[str, Any] | None = None,
                      runtime: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return stable virtual endpoint IDs; no ALSA/WASAPI operation is performed."""
    config = config or {}
    staged = staged or {}
    runtime = runtime or {}
    cards_by_id: dict[str, dict[str, Any]] = {}
    for endpoint in _ENDPOINTS:
        card_id = endpoint["card_id"]
        card = cards_by_id.setdefault(card_id, {
            "index": len(cards_by_id), "id": card_id, "driver": endpoint["driver"],
            "name": endpoint["card_name"], "usb": None,
            "identity": f"virtual-audio:{card_id.lower()}",
            "identity_strength": "deterministic-simulator", "inventory_kind": "simulation",
            "selectable": True, "simulated": True, "endpoints": [],
        })
        directions = endpoint["directions"]
        ep = {
            "device_index": endpoint["device_index"],
            "description": endpoint["description"],
            "directions": list(directions),
            "id": endpoint["id"],
            "selectable": True,
            "simulated": True,
            "sample_rates": list(endpoint["rates"]),
            "channels": endpoint["channels"],
            "sample_formats": list(endpoint["formats"]),
            "valid_bits": list(endpoint["valid_bits"]),
            "channel_counts": list(endpoint["channel_counts"]),
            "format": endpoint["format"],
            "is_default": endpoint["default"],
            "configured_capture": False,
            "configured_playback": False,
            "staged_capture": False,
            "staged_playback": False,
            "runtime_capture_open": False,
            "runtime_playback_open": False,
        }
        capture_selected = (config.get("capture_match") == card_id and
                            str(config.get("capture_dev", 0)) == str(endpoint["device_index"]))
        playback_selected = (config.get("playback_match") == card_id and
                             str(config.get("playback_dev", 0)) == str(endpoint["device_index"]))
        ep["configured_capture"] = "capture" in directions and capture_selected
        ep["configured_playback"] = "playback" in directions and playback_selected
        ep["staged_capture"] = "capture" in directions and staged.get("capture_match") == card_id and str(staged.get("capture_dev", 0)) == str(endpoint["device_index"])
        ep["staged_playback"] = "playback" in directions and staged.get("playback_match") == card_id and str(staged.get("playback_dev", 0)) == str(endpoint["device_index"])
        card["endpoints"].append(ep)
    cards = list(cards_by_id.values())
    return {
        "schema": "1.0",
        "timestamp": _utc_now(),
        "source": ["ChronAura deterministic virtual endpoint simulator"],
        "scan_mode": "simulation",
        "simulation": True,
        "pcm_opened": False,
        "capabilities_verified": False,
        "note": "SANDBOX: periferiche virtuali deterministiche. Nessun dispositivo reale enumerato, aperto o modificato; nessun audio viene acquisito o riprodotto.",
        "cards_available": True,
        "pcm_inventory_available": True,
        "runtime": {"capture_device": None, "capture_open": False,
                    "playback_device": None, "playback_open": False},
        "configured": {k: config.get(k) for k in ("capture_match", "capture_dev", "playback_match", "playback_dev")},
        "staged": {k: staged.get(k) for k in ("capture_match", "capture_dev", "playback_match", "playback_dev") if k in staged},
        "cards": cards,
    }


def resolve_virtual_endpoint(endpoint_id: str, direction: str) -> tuple[str, int] | None:
    if direction not in ("capture", "playback") or not isinstance(endpoint_id, str) or not endpoint_id.startswith("sim:"):
        return None
    for endpoint in _ENDPOINTS:
        if endpoint["id"] == endpoint_id and direction in endpoint["directions"]:
            return endpoint["card_id"], int(endpoint["device_index"])
    return None


def pcm_direct_report(config: dict[str, Any]) -> dict[str, Any]:
    """Describe a simulated PCM Direct match without opening or claiming a PCM stream."""
    capture = next((ep for ep in _ENDPOINTS
                    if ep["card_id"] == config.get("capture_match")
                    and str(ep["device_index"]) == str(config.get("capture_dev", 0))
                    and "capture" in ep["directions"]), None)
    playback = next((ep for ep in _ENDPOINTS
                     if ep["card_id"] == config.get("playback_match")
                     and str(ep["device_index"]) == str(config.get("playback_dev", 0))
                     and "playback" in ep["directions"]), None)
    if capture is None or playback is None:
        return {
            "simulation": True,
            "source": "SIMULATO · nessun PCM aperto",
            "match_status": "unavailable",
            "reason": "Selezionare endpoint virtuali di ingresso e uscita.",
            "spdif_received": None,
            "input_pcm": None,
            "requested_output": None,
            "effective_output": None,
        }

    rate = config.get("capture_rate", 44100)
    valid_bits = config.get("pcm_direct_bits", 24)
    channels = capture["channels"]
    pcm_format = capture["format"]
    container_bits = {"S16_LE": 16, "S24_3LE": 24, "S32_LE": 32}.get(pcm_format)
    spdif_received = {
        "rate_hz": rate,
        "valid_bits": valid_bits,
        "channels": channels,
        "source": "SIMULATO · formato S/PDIF ricevuto",
    }
    input_pcm = {
        "rate_hz": rate,
        "format": pcm_format,
        "channels": channels,
        "container_bits": container_bits,
        "valid_bits": valid_bits,
        "source": "SIMULATO · formato PCM esposto dal driver",
    }
    requested = {
        "rate_hz": rate,
        "format": pcm_format,
        "container_bits": container_bits,
        "valid_bits": valid_bits,
        "channels": channels,
    }
    input_ok = (rate in capture["rates"] and pcm_format in capture["formats"]
                and valid_bits in capture["valid_bits"] and channels in capture["channel_counts"])
    output_ok = (rate in playback["rates"] and pcm_format in playback["formats"]
                 and valid_bits in playback["valid_bits"] and channels in playback["channel_counts"])
    matched = input_ok and output_ok
    return {
        "simulation": True,
        "source": "SIMULATO · profilo endpoint virtuale; nessun PCM aperto",
        "match_status": "simulated-match" if matched else "simulated-incompatible",
        "reason": ("Parametri simulati compatibili; nessuna riproduzione reale."
                   if matched else "Formato/rate/canali non supportati dal profilo virtuale di ingresso o uscita."),
        "spdif_received": spdif_received,
        "input_pcm": input_pcm,
        "requested_output": requested,
        "effective_output": {
            **requested,
            "state": "simulato · non aperto" if matched else "non aperto · incompatibile",
        } if matched else None,
    }
