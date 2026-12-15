"""ChronAura Connect: conservative single-route graph model.

This module validates/stages a 1-source -> 1-DSP-block -> 1-destination graph.
It deliberately does not open devices or claim a live Engine graph swap.
"""
from __future__ import annotations
import json, os, tempfile
from pathlib import Path
from typing import Any

SCHEMA = "chronaura-patchbay/1"
RUNTIME_SCHEMA = "chronaura-patchbay-runtime/1"
DEFAULT_GRAPH = {
    "schema": SCHEMA,
    "source": {"endpoint_id": "sim:input:xfi-hd-optical", "channels": 2, "sample_rate": 44100, "sample_format": "S32_LE"},
    "dsp": {"block": "chronaura-dsp", "enabled": True},
    "destination": {"endpoint_id": "sim:output:topping-e30-usb", "channels": 2, "sample_rate": 44100, "sample_format": "S32_LE"},
    "conversions": [],
}


def _endpoint_index(inventory: dict[str, Any]) -> dict[str, dict[str, Any]]:
    result = {}
    for card in inventory.get("cards", []):
        for ep in card.get("endpoints", []):
            result[str(ep.get("id"))] = {**ep, "card": card}
    return result


def validate_graph(graph: dict[str, Any], inventory: dict[str, Any]) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(graph, dict) or graph.get("schema") != SCHEMA:
        return {"valid": False, "errors": ["schema Patchbay non valido"], "warnings": [], "route": None}
    source, dsp, destination = graph.get("source"), graph.get("dsp"), graph.get("destination")
    if not all(isinstance(x, dict) for x in (source, dsp, destination)):
        return {"valid": False, "errors": ["source, dsp e destination devono essere oggetti"], "warnings": [], "route": None}
    if dsp.get("block") != "chronaura-dsp" or dsp.get("enabled") is not True:
        errors.append("il percorso minimo richiede un solo blocco ChronAura DSP abilitato")
    if graph.get("conversions") != []:
        errors.append("conversioni implicite o non ancora supportate: dichiarare il percorso nativo senza conversioni")
    endpoints = _endpoint_index(inventory)
    src = endpoints.get(str(source.get("endpoint_id")))
    dst = endpoints.get(str(destination.get("endpoint_id")))
    if not src:
        errors.append("endpoint sorgente assente dall'inventario corrente")
    elif "capture" not in src.get("directions", []):
        errors.append("l'endpoint sorgente non supporta capture")
    if not dst:
        errors.append("endpoint destinazione assente dall'inventario corrente")
    elif "playback" not in dst.get("directions", []):
        errors.append("l'endpoint destinazione non supporta playback")
    for label, node in (("sorgente", source), ("destinazione", destination)):
        try:
            channels, rate = int(node.get("channels")), int(node.get("sample_rate"))
        except (TypeError, ValueError):
            errors.append(f"formato {label}: channels/sample_rate non validi")
            continue
        if channels != 2:
            errors.append(f"{label}: la topologia RC3 base richiede stereo (2 canali)")
        if not 8000 <= rate <= 192000:
            errors.append(f"{label}: sample rate fuori intervallo 8000..192000 Hz")
    if src:
        if source.get("sample_rate") not in src.get("sample_rates", []):
            errors.append("sample rate sorgente non dichiarato dall'endpoint")
        if source.get("sample_format") not in src.get("sample_formats", []):
            errors.append("formato sorgente non dichiarato dall'endpoint")
    if dst:
        if destination.get("sample_rate") not in dst.get("sample_rates", []):
            errors.append("sample rate destinazione non dichiarato dall'endpoint")
        if destination.get("sample_format") not in dst.get("sample_formats", []):
            errors.append("formato destinazione non dichiarato dall'endpoint")
    if source.get("sample_rate") != destination.get("sample_rate"):
        errors.append("clock/sample rate differenti: ASRC esplicito non è ancora parte del grafo Patchbay")
    if source.get("channels") != destination.get("channels"):
        errors.append("numero canali differente: conversione non implicita")
    if inventory.get("simulation"):
        warnings.append("validazione su endpoint simulati: nessun dispositivo o flusso audio reale è stato aperto")
    elif not inventory.get("cards"):
        warnings.append("inventario hardware vuoto o non disponibile")
    return {"valid": not errors, "errors": errors, "warnings": warnings,
            "route": {"source": source, "dsp": dsp, "destination": destination} if not errors else None,
            "runtime_applied": False, "engine_graph_swap": "not_implemented"}


def load_graph(path: str | Path) -> dict[str, Any]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("schema") == SCHEMA:
            return data
    except (OSError, ValueError, TypeError):
        pass
    return json.loads(json.dumps(DEFAULT_GRAPH))


def save_graph(path: str | Path, graph: dict[str, Any]) -> dict[str, Any]:
    target = Path(path); target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(graph, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n"); stream.flush(); os.fsync(stream.fileno())
        os.replace(tmp, target)
    finally:
        try: os.unlink(tmp)
        except FileNotFoundError: pass
    return graph


def load_runtime(path: str | Path) -> dict[str, Any]:
    """Read the isolated virtual runtime route; never represents a live audio graph."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("schema") == RUNTIME_SCHEMA:
            return data
    except (OSError, ValueError, TypeError):
        pass
    return {"schema": RUNTIME_SCHEMA, "active": False, "graph": None, "revision": 0,
            "mode": "inactive", "note": "Nessun grafo virtuale applicato."}


def apply_virtual_graph(path: str | Path, graph: dict[str, Any], validation: dict[str, Any]) -> dict[str, Any]:
    """Apply a validated graph to the Sandbox simulator state only."""
    if not validation.get("valid") or not isinstance(validation.get("route"), dict):
        raise ValueError("il grafo deve superare la validazione prima dell'applicazione")
    previous = load_runtime(path)
    state = {"schema": RUNTIME_SCHEMA, "active": True, "graph": graph,
             "revision": int(previous.get("revision", 0)) + 1,
             "mode": "virtual-applied", "applied_at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
             "note": "Grafo applicato esclusivamente al runtime virtuale Sandbox; nessun PCM reale aperto."}
    _atomic_json(path, state)
    return state

def stop_virtual_graph(path: str | Path) -> dict[str, Any]:
    """Stop/rollback the virtual route without touching a native Engine."""
    previous = load_runtime(path)
    state = {"schema": RUNTIME_SCHEMA, "active": False, "graph": None,
             "revision": int(previous.get("revision", 0)) + 1, "mode": "inactive",
             "note": "Grafo virtuale arrestato; nessun dispositivo reale modificato."}
    _atomic_json(path, state)
    return state

def _atomic_json(path: str | Path, payload: dict[str, Any]) -> None:
    target = Path(path); target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n"); stream.flush(); os.fsync(stream.fileno())
        os.replace(tmp, target)
    finally:
        try: os.unlink(tmp)
        except FileNotFoundError: pass
