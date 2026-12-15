"""Physical audio connector compatibility for ChronAura Studio.

This registry is deliberately separate from OS/ALSA/USB transport endpoints.
Only physical audio signal connectors are represented; power and host links are
excluded. Unknown or unverified connector metadata fails closed.
"""
from __future__ import annotations
from typing import Any
import json, os, tempfile
from pathlib import Path

REGISTRY_SCHEMA = "chronaura-physical-audio-ports/1"

DEVICES: dict[str, dict[str, Any]] = {
    "xfi-hd-sb1240": {
        "name": "Creative Sound Blaster X-Fi HD SB1240",
        "panels": {
            "rear": [
                {"id":"xfi:rear:line-in", "label":"LINE IN / PHONO IN · RCA L/R", "connector":"rca_pair", "direction":"in", "protocol":"analog_line", "signal_domain":"analog", "status":"CAPABILITY", "verified_from":"user_photo"},
                {"id":"xfi:rear:line-out", "label":"LINE OUT · RCA L/R", "connector":"rca_pair", "direction":"out", "protocol":"analog_line", "signal_domain":"analog", "status":"CAPABILITY", "verified_from":"user_photo"},
                {"id":"xfi:rear:optical-in", "label":"OPTICAL IN · TOSLINK", "connector":"toslink", "direction":"in", "protocol":"spdif", "signal_domain":"digital", "status":"CAPABILITY", "verified_from":"user_photo"},
                {"id":"xfi:rear:optical-out", "label":"OPTICAL OUT · TOSLINK", "connector":"toslink", "direction":"out", "protocol":"spdif", "signal_domain":"digital", "status":"CAPABILITY", "verified_from":"user_photo"},
                {"id":"xfi:rear:usb", "label":"USB · HOST DATA", "connector":"usb_audio", "direction":"bidir", "protocol":"usb_uac", "signal_domain":"digital_host", "status":"CAPABILITY", "verified_from":"user_spec"},
            ],
            "front": [
                {"id":"xfi:front:headphone-out", "label":"HEADPHONE OUT · JACK", "connector":"jack_6_3", "direction":"out", "protocol":"analog_headphone", "signal_domain":"analog", "status":"CAPABILITY", "verified_from":"user_photo"},
                {"id":"xfi:front:mic-in", "label":"MIC IN · JACK", "connector":"jack_mic", "direction":"in", "protocol":"analog_mic", "signal_domain":"analog", "status":"CAPABILITY", "verified_from":"user_photo"},
            ],
        },
    },
    "topping-e30": {
        "name": "Topping E30 AK4493",
        "panels": {
            "rear": [
                {"id":"e30:rear:rca-out", "label":"RCA OUT · L/R", "connector":"rca_pair", "direction":"out", "protocol":"analog_line", "signal_domain":"analog", "status":"CAPABILITY", "verified_from":"user_photo"},
                {"id":"e30:rear:coax-in", "label":"COAX IN · S/PDIF", "connector":"rca_coax", "direction":"in", "protocol":"spdif", "signal_domain":"digital", "status":"CAPABILITY", "verified_from":"user_photo"},
                {"id":"e30:rear:optical-in", "label":"OPTICAL IN · TOSLINK", "connector":"toslink", "direction":"in", "protocol":"spdif", "signal_domain":"digital", "status":"CAPABILITY", "verified_from":"user_photo"},
                {"id":"e30:rear:usb", "label":"USB · XMOS", "connector":"usb_audio", "direction":"in", "protocol":"usb_uac2", "signal_domain":"digital_host", "status":"CAPABILITY", "verified_from":"user_spec"},
            ],
        },
    },
}

EXCLUDED_PORTS = ("DC 5V", "POWER", "HOST", "SERVICE")


def list_audio_ports() -> dict[str, Any]:
    """Return only physical audio signal ports; USB and power are never emitted."""
    return {
        "schema": REGISTRY_SCHEMA,
        "devices": [
            {"id": device_id, "name": device["name"],
             "panels": {panel: [dict(port) for port in ports]
                        for panel, ports in device["panels"].items()}}
            for device_id, device in DEVICES.items()
        ],
        "excluded_categories": ["host_transport", "usb", "power", "service"],
    }


def _port_index() -> dict[str, dict[str, Any]]:
    return {port["id"]: {**port, "device_id": device_id, "device_name": device["name"], "panel": panel}
            for device_id, device in DEVICES.items()
            for panel, ports in device["panels"].items() for port in ports}


def check_connection(source_port_id: str, destination_port_id: str) -> dict[str, Any]:
    """Check physical OUT -> IN connection; unknown IDs and incomplete metadata fail closed."""
    ports = _port_index()
    src, dst = ports.get(str(source_port_id)), ports.get(str(destination_port_id))
    if not src or not dst:
        return {"status":"UNKNOWN", "compatible":False, "reason":"Porta non presente nel registro audio fisico."}
    if src.get("direction") != "out" or dst.get("direction") != "in":
        return {"status":"INCOMPATIBLE", "compatible":False,
                "reason":"La connessione richiede una porta sorgente OUT e una porta destinazione IN."}
    required = ("connector", "protocol", "signal_domain")
    if any(not src.get(k) or not dst.get(k) for k in required):
        return {"status":"UNKNOWN", "compatible":False, "reason":"Metadati fisici incompleti: compatibilità non dimostrabile."}
    if src["signal_domain"] != dst["signal_domain"]:
        return {"status":"INCOMPATIBLE", "compatible":False, "reason":"Dominio del segnale differente (analogico/digitale)."}
    if src["protocol"] == "analog_headphone" and dst["protocol"] == "analog_line":
        return {"status":"CONDITIONAL", "compatible":False, "reason":"Livello cuffie verso ingresso linea: richiede verifica/attenuazione del livello."}
    if src["protocol"] != dst["protocol"]:
        return {"status":"INCOMPATIBLE", "compatible":False, "reason":"Protocollo audio incompatibile; serve un convertitore esplicito."}
    if src["connector"] != dst["connector"]:
        return {"status":"INCOMPATIBLE", "compatible":False, "reason":"Connettori fisici differenti; un cavo passivo non converte il tipo di collegamento."}
    return {"status":"COMPATIBLE", "compatible":True,
            "reason":"Direzione, connettore fisico, protocollo e dominio del segnale compatibili.",
            "source":src["id"], "destination":dst["id"]}


def validate_connections(connections: list[dict[str, Any]]) -> dict[str, Any]:
    results = []
    for item in connections if isinstance(connections, list) else []:
        results.append(check_connection(item.get("source_port_id", ""), item.get("destination_port_id", "")))
    return {"valid": bool(results) and all(r["compatible"] for r in results),
            "results": results}


PHYSICAL_CONNECTIONS_SCHEMA = "chronaura-physical-audio-connections/1"

def load_saved_connections(path: str | Path) -> list[dict[str, str]]:
    """Load persisted physical patchbay cables; invalid files fail closed to an empty graph."""
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or payload.get("schema") != PHYSICAL_CONNECTIONS_SCHEMA:
            return []
        connections = payload.get("connections")
        if not isinstance(connections, list) or len(connections) > 32:
            return []
        normalized = []
        for item in connections:
            if not isinstance(item, dict):
                return []
            src, dst = str(item.get("source_port_id", "")), str(item.get("destination_port_id", ""))
            if not check_connection(src, dst).get("compatible"):
                return []
            normalized.append({"source_port_id": src, "destination_port_id": dst})
        if len({x["source_port_id"] for x in normalized}) != len(normalized):
            return []
        if len({x["destination_port_id"] for x in normalized}) != len(normalized):
            return []
        return normalized
    except (OSError, ValueError, TypeError):
        return []

def save_connections(path: str | Path, connections: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Validate the complete cable graph, then atomically persist it."""
    if not isinstance(connections, list) or len(connections) > 32:
        raise ValueError("elenco collegamenti non valido o oltre il limite di 32")
    normalized: list[dict[str, str]] = []
    sources, destinations = set(), set()
    for item in connections:
        if not isinstance(item, dict):
            raise ValueError("ogni collegamento deve essere un oggetto")
        src, dst = str(item.get("source_port_id", "")), str(item.get("destination_port_id", ""))
        result = check_connection(src, dst)
        if not result.get("compatible"):
            raise ValueError(result.get("reason", "collegamento incompatibile"))
        if src in sources or dst in destinations:
            raise ValueError("una porta può partecipare a un solo collegamento")
        sources.add(src); destinations.add(dst)
        normalized.append({"source_port_id": src, "destination_port_id": dst})
    target = Path(path); target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump({"schema": PHYSICAL_CONNECTIONS_SCHEMA, "connections": normalized},
                      stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n"); stream.flush(); os.fsync(stream.fileno())
        os.replace(tmp, target)
    finally:
        try: os.unlink(tmp)
        except FileNotFoundError: pass
    return normalized
