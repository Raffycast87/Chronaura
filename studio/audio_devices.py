#!/usr/bin/env python3
"""Read-only ALSA/USB inventory for ChronAura Studio.

This module only reads procfs/sysfs and the engine status file. It never opens
ALSA PCM endpoints and never probes audio by playing or capturing samples.
"""
from __future__ import annotations

import re
import os
import json
import time
import hashlib
import platform
import subprocess
import threading
from datetime import datetime, timezone
from pathlib import Path

CARD_RE = re.compile(r"^\s*(\d+)\s+\[([^\]]+)\]\s*:\s*(.*?)\s+-\s*(.*?)\s*$")
PCM_RE = re.compile(r"^\s*(\d+)-(\d+)\s*:\s*(.*)$")


def _read(path: Path):
    try:
        return path.read_text(errors="replace").strip()
    except OSError:
        return None


def parse_cards(text: str):
    cards = []
    for line in (text or "").splitlines():
        match = CARD_RE.match(line)
        if not match:
            continue
        index, card_id, driver, name = match.groups()
        cards.append({
            "index": int(index), "id": card_id.strip(), "driver": driver.strip(),
            "name": name.strip(), "endpoints": [],
        })
    return cards


def parse_pcms(text: str):
    endpoints = {}
    for line in (text or "").splitlines():
        match = PCM_RE.match(line)
        if not match:
            continue
        card_index, device_index, description = match.groups()
        lower = description.lower()
        directions = []
        if re.search(r"\bcapture\b", lower):
            directions.append("capture")
        if re.search(r"\bplayback\b", lower):
            directions.append("playback")
        key = (int(card_index), int(device_index))
        endpoints[key] = {
            "device_index": int(device_index),
            "description": description.strip(),
            "directions": directions,
        }
    return endpoints


def _usb_details(sys_class_sound: Path, card_index: int):
    link = sys_class_sound / f"card{card_index}" / "device"
    try:
        node = link.resolve(strict=True)
    except OSError:
        return {"usb": False, "vid": None, "pid": None, "manufacturer": None,
                "product": None, "serial": None, "sysfs_path": None,
                "identity": None, "identity_strength": "alsa-id"}
    for candidate in (node, *node.parents):
        vid = _read(candidate / "idVendor")
        pid = _read(candidate / "idProduct")
        if vid and pid:
            manufacturer = _read(candidate / "manufacturer")
            product = _read(candidate / "product")
            serial = _read(candidate / "serial")
            if serial:
                identity = f"usb:{vid.lower()}:{pid.lower()}:{serial}"
                strength = "usb-serial"
            else:
                identity = f"usb:{vid.lower()}:{pid.lower()}@{candidate}"
                strength = "usb-topology"
            return {"usb": True, "vid": vid.lower(), "pid": pid.lower(),
                    "manufacturer": manufacturer, "product": product,
                    "serial": serial, "sysfs_path": str(candidate),
                    "identity": identity, "identity_strength": strength}
    return {"usb": False, "vid": None, "pid": None, "manufacturer": None,
            "product": None, "serial": None, "sysfs_path": str(node),
            "identity": None, "identity_strength": "alsa-id"}


def _configured_match(card, match_value):
    if not match_value:
        return False
    needle = str(match_value).strip().lower()
    return needle in {str(card.get("id", "")).lower(), str(card.get("driver", "")).lower(),
                      str(card.get("name", "")).lower()}


def _runtime_match(runtime_device, card, device_index):
    if not runtime_device:
        return False
    value = str(runtime_device).lower()
    card_id = str(card.get("id", "")).lower()
    return (f"card={card_id}" in value or f"card={card.get('index')}" in value) and (
        f"dev={device_index}" in value or value.endswith(f",{device_index}")
    )


_WASAPI_CACHE = None
_WASAPI_CACHE_AT = 0.0
_WASAPI_CACHE_LOCK = threading.Lock()
_WASAPI_CACHE_TTL_S = 3.0


def _windows_match(match_value, endpoint_id, endpoint_name):
    """Mirror the Engine's word-based matching for human-readable Windows config."""
    value = str(match_value or "").strip()
    if not value:
        return False
    if value == endpoint_id:
        return True
    haystack = re.sub(r"[^a-z0-9]+", " ", f"{endpoint_id} {endpoint_name}".lower())
    for token in value.split(","):
        needle = re.sub(r"[^a-z0-9]+", " ", token.lower()).strip()
        if len(needle) >= 3 and needle in haystack:
            return True
    return False


def _wasapi_probe_candidates():
    configured = os.environ.get("CHRONAURA_WASAPI_PROBE")
    if configured:
        yield Path(configured).expanduser()
    root = Path(__file__).resolve().parents[1]
    yield root / "build" / "windows" / "chronaura_wasapi_probe.exe"
    yield root / "build" / "windows" / "Release" / "chronaura_wasapi_probe.exe"
    yield root / "build" / "windows" / "Debug" / "chronaura_wasapi_probe.exe"
    yield root / "build" / "chronaura_wasapi_probe"
    yield root / "dsp-evolution" / "build" / "windows" / "chronaura_wasapi_probe.exe"
    yield root / "dsp-evolution" / "build" / "windows" / "Release" / "chronaura_wasapi_probe.exe"


def _load_wasapi_probe_payload():
    global _WASAPI_CACHE, _WASAPI_CACHE_AT
    now = time.monotonic()
    with _WASAPI_CACHE_LOCK:
        if _WASAPI_CACHE is not None and now - _WASAPI_CACHE_AT < _WASAPI_CACHE_TTL_S:
            return dict(_WASAPI_CACHE), None
        for candidate in _wasapi_probe_candidates():
            if not candidate.is_file():
                continue
            try:
                completed = subprocess.run(
                    [str(candidate), "--json"], capture_output=True, text=True,
                    timeout=3.0, check=True,
                )
                payload = json.loads(completed.stdout)
                if not isinstance(payload, dict):
                    raise ValueError("payload probe WASAPI non è un oggetto JSON")
                if (payload.get("schema") != "chronaura-wasapi-endpoints/1" or
                        payload.get("pcm_opened") is not False or
                        payload.get("capabilities_verified") is not False):
                    raise ValueError("schema/proprietà probe WASAPI non valide")
                if not isinstance(payload.get("capture"), list) or not isinstance(payload.get("playback"), list):
                    raise ValueError("elenchi endpoint WASAPI mancanti")
                _WASAPI_CACHE = payload
                _WASAPI_CACHE_AT = now
                return dict(payload), None
            except (OSError, subprocess.SubprocessError, ValueError, json.JSONDecodeError) as exc:
                return None, f"Probe WASAPI non disponibile: {exc}"
        return None, "Probe nativo WASAPI non trovato; inventario PortAudio usato come fallback."


def _windows_inventory_from_probe(payload, config=None, runtime=None, staged=None):
    config = config or {}
    runtime = runtime or {}
    staged = staged or {}
    cards = []
    cap_runtime = runtime.get("capture", {}) if isinstance(runtime, dict) else {}
    play_runtime = runtime.get("playback", {}) if isinstance(runtime, dict) else {}
    for direction in ("capture", "playback"):
        match_key = "capture_match" if direction == "capture" else "playback_match"
        runtime_device = cap_runtime.get("device") if direction == "capture" else play_runtime.get("device")
        runtime_open = bool(cap_runtime.get("open")) if direction == "capture" else bool(play_runtime.get("open"))
        configured_match = config.get(match_key, "")
        staged_match = staged.get(match_key, "")
        for endpoint in payload.get(direction, []):
            if not isinstance(endpoint, dict):
                continue
            endpoint_id = endpoint.get("id")
            name = endpoint.get("name")
            if not isinstance(endpoint_id, str) or not endpoint_id or len(endpoint_id) > 1024 or not isinstance(name, str):
                continue
            identity = "wasapi-endpoint:" + hashlib.sha256(endpoint_id.encode("utf-8")).hexdigest()
            endpoint_row = {
                "device_index": 0, "description": name, "directions": [direction],
                "id": endpoint_id,
                "selectable": True,
                "configured_capture": direction == "capture" and _windows_match(configured_match, endpoint_id, name),
                "configured_playback": direction == "playback" and _windows_match(configured_match, endpoint_id, name),
                "staged_capture": direction == "capture" and _windows_match(staged_match, endpoint_id, name),
                "staged_playback": direction == "playback" and _windows_match(staged_match, endpoint_id, name),
                "runtime_capture_open": direction == "capture" and runtime_open and runtime_device == endpoint_id,
                "runtime_playback_open": direction == "playback" and runtime_open and runtime_device == endpoint_id,
                "is_default": bool(endpoint.get("is_default")),
            }
            cards.append({
                "index": len(cards), "id": endpoint_id, "driver": "WASAPI", "name": name,
                "host_api": "WASAPI", "usb": None, "identity": identity,
                "identity_strength": "wasapi-endpoint-id", "inventory_kind": "wasapi",
                "endpoints": [endpoint_row],
            })
    return cards


def enumerate_devices(config=None, runtime=None, staged=None, proc_root=Path("/proc/asound"),
                       sys_class_sound=Path("/sys/class/sound")):
    """Return cards and PCM endpoints using read-only kernel inventories.

    Configured values describe the file applied to the Engine; staged values are
    shown separately and never imply that an endpoint is already open.
    """
    config = config or {}
    runtime = runtime or {}
    staged = staged or {}
    if platform.system() == "Windows":
        payload, probe_error = _load_wasapi_probe_payload()
        if payload is not None:
            cards = _windows_inventory_from_probe(payload, config, runtime, staged)
            return {"schema": "1.0", "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
                "source": ["MMDevice API / WASAPI native probe"], "scan_mode": "read-only", "pcm_opened": False,
                "capabilities_verified": False,
                "note": "Endpoint WASAPI MMDevice con ID nativo persistente; nessun flusso audio aperto. Formati, rate, clock e latenza sono verificati solo all'apertura Engine.",
                "cards_available": True, "pcm_inventory_available": True, "host_apis": ["WASAPI"],
                "configured": {"capture_match": config.get("capture_match"), "playback_match": config.get("playback_match")},
                "staged": {k: staged.get(k) for k in ("capture_match", "capture_dev", "playback_match", "playback_dev") if k in staged},
                "runtime": {"capture_device": runtime.get("capture", {}).get("device") if isinstance(runtime, dict) else None,
                    "capture_open": bool(runtime.get("capture", {}).get("open")) if isinstance(runtime, dict) else False,
                    "playback_device": runtime.get("playback", {}).get("device") if isinstance(runtime, dict) else None,
                    "playback_open": bool(runtime.get("playback", {}).get("open")) if isinstance(runtime, dict) else False},
                "cards": cards}
        # PortAudio fallback is informative only and does not provide the native
        # IMMDevice IDs required by the Engine. It must never be used to stage a
        # native WASAPI selection.
        cards = []
        try:
            import sounddevice as sd
            hostapis = sd.query_hostapis()
            devices = sd.query_devices()
            for index, dev in enumerate(devices):
                api_index = int(dev.get("hostapi", -1))
                api = hostapis[api_index].get("name", "unknown") if 0 <= api_index < len(hostapis) else "unknown"
                inputs = int(dev.get("max_input_channels", 0) or 0)
                outputs = int(dev.get("max_output_channels", 0) or 0)
                directions = []
                if inputs > 0: directions.append("capture")
                if outputs > 0: directions.append("playback")
                if not directions: continue
                cards.append({"index": index, "id": f"portaudio:{api_index}:{index}",
                    "driver": api, "name": str(dev.get("name", f"Audio device {index}")),
                    "host_api": api, "default_samplerate": dev.get("default_samplerate"),
                    "max_input_channels": inputs, "max_output_channels": outputs,
                    "selectable": False,
                    "usb": None, "identity": f"windows-session:{api_index}:{index}",
                    "identity_strength": "session-local-index", "inventory_kind": "portaudio-fallback",
                    "endpoints": [{"device_index": index, "description": str(dev.get("name", "")),
                        "directions": directions, "id": f"portaudio:{api_index}:{index}",
                        "selectable": False,
                        "configured_capture": False, "configured_playback": False,
                        "staged_capture": False, "staged_playback": False,
                        "runtime_capture_open": False, "runtime_playback_open": False}]})
            host_api_names = [str(x.get("name", "unknown")) for x in hostapis]
            note = (probe_error + " " if probe_error else "") + "Endpoint PortAudio informativi: indici temporanei, non selezionabili dal motore WASAPI nativo. Installare la build chronaura_wasapi_probe.exe per usare gli ID MMDevice."
            source = "sounddevice/PortAudio-fallback"
            available = True
        except (ImportError, OSError, RuntimeError, ValueError) as exc:
            host_api_names = []
            note = f"{probe_error or ''} Enumerazione Windows non disponibile: {exc}. Installare il probe nativo oppure requirements-windows-audio.txt nella root del workspace."
            source = "unavailable"
            available = False
        return {"schema": "1.0", "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
            "source": [source], "scan_mode": "read-only", "pcm_opened": False,
            "capabilities_verified": False, "note": note, "cards_available": available,
            "pcm_inventory_available": available, "host_apis": host_api_names,
            "configured": {"capture_match": config.get("capture_match"), "playback_match": config.get("playback_match")},
            "staged": {k: staged.get(k) for k in ("capture_match", "capture_dev", "playback_match", "playback_dev") if k in staged},
            "runtime": {"capture_device": None, "capture_open": False, "playback_device": None, "playback_open": False},
            "cards": cards}
    cards_path = Path(proc_root) / "cards"
    pcm_path = Path(proc_root) / "pcm"
    cards_text = _read(cards_path)
    pcm_text = _read(pcm_path)
    inventory_errors = []
    if cards_text is None:
        inventory_errors.append(f"Impossibile leggere {cards_path}")
    if pcm_text is None:
        inventory_errors.append(f"Impossibile leggere {pcm_path}")
    cards = parse_cards(cards_text or "")
    pcm_map = parse_pcms(pcm_text or "")
    capture_match = config.get("capture_match", "")
    playback_match = config.get("playback_match", "")
    try:
        capture_dev = int(config.get("capture_dev", 0))
    except (TypeError, ValueError):
        capture_dev = None
    try:
        playback_dev = int(config.get("playback_dev", 0))
    except (TypeError, ValueError):
        playback_dev = None
    cap_runtime = runtime.get("capture", {}) if isinstance(runtime, dict) else {}
    play_runtime = runtime.get("playback", {}) if isinstance(runtime, dict) else {}
    for card in cards:
        usb = _usb_details(Path(sys_class_sound), card["index"])
        card.update(usb)
        card["identity"] = card.get("identity") or f"alsa:{card['id']}"
        for (card_index, device_index), endpoint in pcm_map.items():
            if card_index != card["index"]:
                continue
            configured_capture = _configured_match(card, capture_match) and capture_dev == device_index
            configured_playback = _configured_match(card, playback_match) and playback_dev == device_index
            staged_capture = _configured_match(card, staged.get("capture_match", "")) and str(staged.get("capture_dev", "")) == str(device_index)
            staged_playback = _configured_match(card, staged.get("playback_match", "")) and str(staged.get("playback_dev", "")) == str(device_index)
            capture_open = bool(cap_runtime.get("open")) and _runtime_match(cap_runtime.get("device"), card, device_index)
            playback_open = bool(play_runtime.get("open")) and _runtime_match(play_runtime.get("device"), card, device_index)
            directions = endpoint["directions"]
            card["endpoints"].append({
                **endpoint,
                "id": f"hw:CARD={card['id']},DEV={device_index}",
                "configured_capture": configured_capture and "capture" in directions,
                "configured_playback": configured_playback and "playback" in directions,
                "staged_capture": staged_capture and "capture" in directions,
                "staged_playback": staged_playback and "playback" in directions,
                "runtime_capture_open": capture_open and "capture" in directions,
                "runtime_playback_open": playback_open and "playback" in directions,
            })
    return {
        "schema": "1.0",
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "source": ["/proc/asound/cards", "/proc/asound/pcm", "/sys/class/sound"],
        "scan_mode": "read-only",
        "pcm_opened": False,
        "capabilities_verified": False,
        "note": ("Inventario ALSA kernel read-only: nessun PCM aperto. "
                 "Card e direzioni provengono da /proc/asound/cards e /proc/asound/pcm; "
                 "formati/rate/canali effettivi sono noti solo dopo la negoziazione Engine."),
        "cards_available": cards_text is not None,
        "pcm_inventory_available": pcm_text is not None,
        "scan_status": ("available" if cards_text is not None and pcm_text is not None
                        else "partial" if cards_text is not None or pcm_text is not None
                        else "unavailable"),
        "inventory_errors": inventory_errors,
        "configured": {
            "capture_match": capture_match or None, "capture_dev": capture_dev,
            "playback_match": playback_match or None, "playback_dev": playback_dev,
        },
        "staged": {k: staged.get(k) for k in ("capture_match", "capture_dev", "playback_match", "playback_dev") if k in staged},
        "runtime": {
            "capture_device": cap_runtime.get("device"), "capture_open": bool(cap_runtime.get("open")),
            "playback_device": play_runtime.get("device"), "playback_open": bool(play_runtime.get("open")),
        },
        "cards": cards,
    }
