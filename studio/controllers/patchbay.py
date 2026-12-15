"""Patchbay controller for ChronAura Studio API v1."""
from __future__ import annotations

from connector_compatibility import (
    list_audio_ports, check_connection, validate_connections,
    load_saved_connections, save_connections
)
from patchbay import (
    load_graph as load_patchbay_graph, save_graph as save_patchbay_graph,
    validate_graph as validate_patchbay_graph, load_runtime as load_patchbay_runtime,
    apply_virtual_graph, stop_virtual_graph
)
from simulation_engine import command as simulation_engine_command


class PatchbayController:
    """Handles patchbay and physical-patchbay endpoints."""

    def __init__(self, patchbay_path, patchbay_runtime_path, physical_patchbay_path,
                 devices_fn, simulation_enabled_fn, config_write_lock, lab_workspace):
        self._pp = patchbay_path
        self._prp = patchbay_runtime_path
        self._ppp = physical_patchbay_path
        self._devices_fn = devices_fn
        self._sim_enabled = simulation_enabled_fn
        self._lock = config_write_lock
        self._workspace = lab_workspace

    def handle_get(self, path: str):
        if path == "/api/v1/patchbay":
            graph = load_patchbay_graph(self._pp)
            return 200, {
                "schema": "chronaura-patchbay/1", "graph": graph,
                "validation": validate_patchbay_graph(graph, self._devices_fn()),
                "simulation": self._sim_enabled(),
                "runtime": load_patchbay_runtime(self._prp),
                "apply_supported": self._sim_enabled(),
                "native_apply_supported": False,
                "note": "Apply disponibile esclusivamente nel runtime virtuale Sandbox.",
            }, None
        if path == "/api/v1/physical-patchbay/ports":
            return 200, list_audio_ports(), None
        if path == "/api/v1/physical-patchbay/connections":
            return 200, {
                "schema": "chronaura-physical-audio-connections/1",
                "connections": load_saved_connections(self._ppp)
            }, None
        return None

    def handle_put(self, path: str, body: dict | None):
        if path == "/api/v1/patchbay/staged":
            if body is None or set(body) != {"graph"} or not isinstance(body.get("graph"), dict):
                return 400, {"error": "inviare esclusivamente l'oggetto graph"}, None
            validation = validate_patchbay_graph(body["graph"], self._devices_fn())
            if not validation["valid"]:
                return 409, {"error": "grafo Patchbay non valido", "validation": validation}, None
            with self._lock:
                save_patchbay_graph(self._pp, body["graph"])
            return 200, {"ok": True, "staged": True, "runtime_applied": False,
                        "validation": validation, "note": "Grafo validato e salvato in staged."}, None
        return None

    def handle_post(self, path: str, body: dict | None):
        if path == "/api/v1/physical-patchbay/connections":
            if not isinstance(body, dict) or not isinstance(body.get("connections"), list):
                return 400, {"error": "specificare connections come elenco"}, None
            try:
                saved = save_connections(self._ppp, body["connections"])
                return 200, {"ok": True, "connections": saved, "note": "Cablaggio fisico salvato."}, None
            except ValueError as exc:
                return 400, {"error": str(exc)}, None
            except OSError:
                return 500, {"error": "Impossibile salvare il cablaggio fisico."}, None
        if path == "/api/v1/physical-patchbay/validate":
            if not isinstance(body, dict):
                return 400, {"error": "payload non valido"}, None
            if "source_port_id" in body and "destination_port_id" in body:
                return 200, check_connection(body["source_port_id"], body["destination_port_id"]), None
            if "connections" in body and isinstance(body["connections"], list):
                return 200, validate_connections(body["connections"]), None
            return 400, {"error": "specificare source_port_id/destination_port_id oppure connections"}, None
        if path == "/api/v1/patchbay/apply":
            if body != {}:
                return 400, {"error": "Apply Patchbay non accetta parametri; inviare un oggetto vuoto"}, None
            if not self._sim_enabled():
                return 409, {"error": "Apply Patchbay consentito soltanto con Sandbox virtuale attivo", "engine_untouched": True}, None
            graph = load_patchbay_graph(self._pp)
            validation = validate_patchbay_graph(graph, self._devices_fn())
            if not validation.get("valid"):
                return 409, {"error": "grafo Patchbay non valido o endpoint non più disponibile", "validation": validation}, None
            with self._lock:
                runtime = apply_virtual_graph(self._prp, graph, validation)
            return 200, {"ok": True, "runtime": runtime, "simulation": True, "native_engine_touched": False}, None
        if path == "/api/v1/patchbay/stop":
            if body != {}:
                return 400, {"error": "Stop Patchbay non accetta parametri; inviare un oggetto vuoto"}, None
            if not self._sim_enabled():
                return 409, {"error": "Stop Patchbay virtuale consentito soltanto con Sandbox attivo", "engine_untouched": True}, None
            with self._lock:
                runtime = stop_virtual_graph(self._prp)
                simulation_engine_command("route", {"apply": False}, self._workspace, runtime)
            return 200, {"ok": True, "runtime": runtime, "simulation": True, "native_engine_touched": False}, None
        return None
