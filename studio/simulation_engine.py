"""Sandbox-only Engine session and transport facade.

WAV loading qualifies the offline C++ oracle against the framed PCM worker, then
starts a persistent worker session for bounded, state-preserving Play/Pause/Resume
consumption. It never opens ALSA/WASAPI or claims a hardware realtime callback.
The file sink remains a compatibility path for test fixtures without source/CAF data.
"""
from __future__ import annotations

import atexit
import os
import struct
import threading
import time
from pathlib import Path

from virtual_dac_lab.domain.store import atomic_json, load_json
from virtual_dac_lab.domain.contracts import validate_job
from virtual_dac_lab.tasks.render_cpp import render_cpp_wav
from pcm_virtual_sink import consume_pcm32, PcmVirtualSinkError
from pcm_stream_session import PcmStreamSession
from virtual_dac_lab.tasks.render_cpp import _stream_worker_path
from patchbay_routing import CompiledRouting, apply_routing, compile_routing

_LOCK = threading.RLock()
_SESSIONS: dict[str, PcmStreamSession] = {}


def _stream_spec(payload: dict, result: dict, workspace: Path) -> dict:
    root = workspace.resolve()
    candidate = (root / "candidates" / "filters" / payload["candidate_id"]).resolve()
    meta = load_json(candidate / "candidate.json", None)
    if not isinstance(meta, dict) or meta.get("kind") != "fir-caf":
        raise ValueError("candidato FIR CAF non valido per la sessione PCM")
    caf = (candidate / meta.get("file", "")).resolve()
    if candidate not in caf.parents or not caf.is_file():
        raise ValueError("CAF candidato mancante per la sessione PCM")
    metrics = result["cpp_metrics"]
    gain = float(metrics.get("gain_db_applied", -float(payload.get("headroom_db", 3.0))))
    return {"source": str((root / result["input"]).resolve()), "caf": str(caf),
            "worker": str(_stream_worker_path()), "eq": payload.get("eq", "off"),
            "gain": gain, "bits": int(payload.get("bits", 24)),
            "dither": payload.get("dither", "tpdf")}


def _open_stream(spec: dict) -> PcmStreamSession:
    command = [spec["worker"], spec["caf"], spec["eq"], str(spec["gain"]),
               str(spec["bits"]), spec["dither"]]
    return PcmStreamSession(command, spec["source"])


def _close_stream(session_id: str | None) -> None:
    if session_id and session_id in _SESSIONS:
        _SESSIONS.pop(session_id).close()


def _shutdown_streams() -> None:
    for session_id in tuple(_SESSIONS):
        _close_stream(session_id)


atexit.register(_shutdown_streams)


def _measure_pcm(data: bytes) -> dict:
    import hashlib, math
    samples = peak = sum_squares = 0
    for left, right in struct.iter_unpack("<ii", data):
        for value in (left, right):
            normalized = value / 2147483648.0
            peak = max(peak, abs(normalized))
            sum_squares += normalized * normalized
            samples += 1
    return {"frames_consumed": len(data) // 8, "blocks_consumed": 1 if data else 0,
            "format": "stereo-pcm32", "sample_count": samples, "sum_squares": sum_squares,
            "peak_fs": peak, "rms_fs": math.sqrt(sum_squares / samples) if samples else 0.0,
            "sha256": hashlib.sha256(data).hexdigest()}


def _compiled_state(routing: CompiledRouting) -> dict:
    """JSON-safe snapshot of a compiled matrix, persisted inside the engine state."""
    return {"source_channels": routing.source_channels,
            "destination_channels": routing.destination_channels,
            "connections": [[src, dst, gain] for src, dst, gain in routing.connections]}


def _active_routing(state: dict) -> CompiledRouting | None:
    """Rebuild the compiled matrix applied to the PCM data path, or None if detached.

    The fail-closed gate is compile_routing() at route time; this only guards
    against a malformed persisted matrix and then behaves as no routing.
    """
    routing = state.get("routing")
    if not isinstance(routing, dict) or not routing.get("active"):
        return None
    compiled = routing.get("compiled")
    if not isinstance(compiled, dict):
        return None
    try:
        connections = compiled["connections"]
        if not isinstance(connections, list):
            return None
        return CompiledRouting(int(compiled["source_channels"]), int(compiled["destination_channels"]),
                               tuple((int(src), int(dst), float(gain)) for src, dst, gain in connections))
    except (KeyError, TypeError, ValueError):
        return None


def _path() -> Path:
    configured = os.environ.get("CHRONAURA_SIM_ENGINE_STATE")
    if configured:
        return Path(configured)
    simulation = Path(os.environ.get("CHRONAURA_SIMULATION_STATE", "/tmp/chronaura-simulation.json"))
    return simulation.with_name("simulation-engine-session.json")


def _empty() -> dict:
    return {
        "schema": "chronaura-sandbox-engine/1", "engine": "stopped",
        "transport": "empty", "source": None, "render": None,
        "routing": {"active": False, "source": "patchbay-virtual-runtime"},
        "position_frames": 0, "play_started_at": None, "native_engine_touched": False,
        "audio_device_opened": False, "pcm_sink": {"frames_consumed": 0, "blocks_consumed": 0, "block_frames": 4096,
                      "samples_observed": 0, "sum_squares": 0.0, "peak_fs": 0.0, "rms_fs": 0.0},
    }


def _advance(state: dict, now: float | None = None) -> bool:
    """Consume the elapsed PCM budget from the rendered file in bounded blocks."""
    if state.get("transport") != "playing":
        return False
    rate = int(state.get("sample_rate_hz") or 0)
    total = int(state.get("output_frames") or 0)
    started = state.get("play_started_at")
    pcm_path = state.get("pcm_sink_path")
    if rate <= 0 or total <= 0 or not isinstance(started, (int, float)) or not pcm_path:
        state["transport"] = "error"
        state["play_started_at"] = None
        state["transport_error"] = "configurazione PCM virtual sink incompleta"
        return True
    now = time.time() if now is None else now
    base = max(0, int(state.get("position_frames") or 0))
    wanted = min(total, base + max(0, int((now - started) * rate)))
    budget = max(0, wanted - base)
    if budget:
        try:
            session_id = state.get("stream_session_id")
            session = _SESSIONS.get(session_id) if session_id else None
            if session is not None:
                data = session.read_frames(budget)
                if session.error:
                    raise PcmVirtualSinkError(f"sessione PCM C++: {session.error}")
                # Patchbay routing is a pure data-path transform applied AFTER the
                # worker and BEFORE the sink metrics; the worker pipe is untouched.
                compiled = _active_routing(state)
                if compiled is not None:
                    data = apply_routing(data, compiled)
                result = _measure_pcm(data)
                result["frames_consumed"] = len(data) // 8
            else:
                result = consume_pcm32(pcm_path, base, budget, rate)
        except (PcmVirtualSinkError, OSError) as exc:
            state["transport"] = "error"
            state["transport_error"] = str(exc)
            state["play_started_at"] = None
            return True
        sink = state.setdefault("pcm_sink", {"frames_consumed": 0, "blocks_consumed": 0, "block_frames": 4096})
        sink["frames_consumed"] = int(sink.get("frames_consumed", 0)) + result["frames_consumed"]
        sink["blocks_consumed"] = int(sink.get("blocks_consumed", 0)) + result["blocks_consumed"]
        sink["last_format"] = result["format"]
        sink["samples_observed"] = int(sink.get("samples_observed", 0)) + result["sample_count"]
        sink["sum_squares"] = float(sink.get("sum_squares", 0.0)) + result["sum_squares"]
        sink["peak_fs"] = max(float(sink.get("peak_fs", 0.0)), result["peak_fs"])
        observed = sink["samples_observed"]
        sink["rms_fs"] = (sink["sum_squares"] / observed) ** 0.5 if observed else 0.0
        sink["last_chunk_sha256"] = result["sha256"]
        state["position_frames"] = base + result["frames_consumed"]
    if state.get("position_frames", 0) >= total:
        state["transport"] = "ended"
        state["play_started_at"] = None
    else:
        # Re-anchor only by frames actually consumed; short reads never skip PCM.
        consumed = int(state.get("position_frames", 0)) - base
        state["play_started_at"] = now - max(0, budget - consumed) / rate
    return True


def _decorate(state: dict) -> dict:
    rate = int(state.get("sample_rate_hz") or 0)
    total = int(state.get("output_frames") or 0)
    position = int(state.get("position_frames") or 0)
    duration = total / rate if rate > 0 else 0.0
    public = {key: value for key, value in state.items() if key != "pcm_sink_path"}
    return {**public, "position_seconds": position / rate if rate > 0 else 0.0,
            "duration_seconds": duration,
            "progress": min(1.0, position / total) if total > 0 else 0.0,
            "simulation_only": True, "native_engine_touched": False,
            "audio_device_opened": False}


def snapshot() -> dict:
    with _LOCK:
        state = load_json(_path(), None)
        if not isinstance(state, dict) or state.get("schema") != "chronaura-sandbox-engine/1":
            state = _empty()
        if _advance(state):
            atomic_json(_path(), state)
        return _decorate(state)


def _save(state: dict) -> dict:
    atomic_json(_path(), state)
    return snapshot()


def command(action: str, body: dict, workspace: Path, patchbay_runtime: dict | None = None) -> dict:
    if not isinstance(body, dict):
        raise ValueError("payload deve essere un oggetto JSON")
    with _LOCK:
        current = load_json(_path(), None)
        state = current if isinstance(current, dict) and current.get("schema") == "chronaura-sandbox-engine/1" else _empty()
        if action == "start":
            if body:
                raise ValueError("start non accetta parametri")
            state["engine"] = "running"
            if state.get("render"):
                state["transport"] = "ready"
            return _save(state)
        if action == "load":
            if set(body) - {"input_relative_path", "candidate_id", "headroom_db", "eq", "bits", "dither"}:
                raise ValueError("campi load non ammessi")
            if state.get("engine") != "running":
                raise ValueError("avviare il motore Sandbox prima di caricare la sorgente")
            payload = validate_job("render.cpp.wav", body)
            result = render_cpp_wav(payload, workspace)
            _close_stream(state.get("stream_session_id"))
            state.pop("stream_session_id", None)
            state.pop("stream_spec", None)
            try:
                spec = _stream_spec(payload, result, workspace)
            except (KeyError, OSError, ValueError):
                # Test fixtures and older render manifests may not carry source/CAF files.
                spec = None
            if spec is not None:
                session = _open_stream(spec)
                session_id = str(result.get("render_id") or result["output_sha256"])
                _SESSIONS[session_id] = session
                state["stream_session_id"] = session_id
                state["stream_spec"] = spec
            state["source"] = {"path": result["input"], "sha256": result["input_sha256"]}
            state["pcm_sink_path"] = str((workspace / result["output"]).resolve())
            rate = int(result["cpp_metrics"].get("output_sample_rate_hz") or result["cpp_metrics"].get("output_rate") or 0)
            frames = int(result["cpp_metrics"].get("output_frames") or 0)
            artifact = consume_pcm32(state["pcm_sink_path"], 0, 0, rate)
            if artifact["total_frames"] != frames:
                raise ValueError("durata WAV PCM32 non coerente con le metriche del renderer C++")
            state["render"] = {"path": result["output"], "sha256": result["output_sha256"],
                               "renderer": result["renderer"], "metrics": result["cpp_metrics"],
                               "stream_worker": result.get("stream_worker"),
                               "report": result.get("render_id")}
            state["transport"] = "ready"
            state["position_frames"] = 0
            state["play_started_at"] = None
            state["sample_rate_hz"] = rate
            state["output_frames"] = result["cpp_metrics"].get("output_frames")
            state["dsp_backend"] = "C++ PCM block worker (bit-exact checked against offline renderer)"
            state["transport_backend"] = ("persistent C++ PCM stream session (bounded Sandbox queue)"
                                           if state.get("stream_session_id") else
                                           "PCM32 virtual sink (worker-produced WAV; compatibility consumer)")
            state["transport_error"] = None
            state["pcm_sink"] = {"frames_consumed": 0, "blocks_consumed": 0, "block_frames": 4096,
                                 "samples_observed": 0, "sum_squares": 0.0, "peak_fs": 0.0, "rms_fs": 0.0}
            return _save(state)
        if action == "play":
            if body:
                raise ValueError("play non accetta parametri")
            if state.get("engine") != "running" or not state.get("render"):
                raise ValueError("serve un Engine avviato con una sorgente elaborata")
            if not state.get("routing", {}).get("active"):
                raise ValueError("applicare il routing Patchbay prima di avviare il trasporto Sandbox")
            if state.get("transport") == "ended":
                _close_stream(state.get("stream_session_id"))
                if state.get("stream_spec"):
                    _SESSIONS[state["stream_session_id"]] = _open_stream(state["stream_spec"])
                state["position_frames"] = 0
                state["pcm_sink"] = {"frames_consumed": 0, "blocks_consumed": 0, "block_frames": 4096,
                                 "samples_observed": 0, "sum_squares": 0.0, "peak_fs": 0.0, "rms_fs": 0.0}
            state["transport"] = "playing"
            state["play_started_at"] = time.time()
            return _save(state)
        if action == "pause":
            if body:
                raise ValueError("pause non accetta parametri")
            if state.get("engine") != "running" or state.get("transport") != "playing":
                raise ValueError("il trasporto non è in riproduzione")
            _advance(state)
            if state.get("transport") == "ended":
                return _save(state)
            state["transport"] = "paused"
            state["play_started_at"] = None
            return _save(state)
        if action == "stop":
            if body:
                raise ValueError("stop non accetta parametri")
            _close_stream(state.get("stream_session_id"))
            state["engine"] = "stopped"
            state["transport"] = "stopped" if state.get("render") else "empty"
            state["position_frames"] = 0
            state["play_started_at"] = None
            state["pcm_sink"] = {"frames_consumed": 0, "blocks_consumed": 0, "block_frames": 4096,
                                 "samples_observed": 0, "sum_squares": 0.0, "peak_fs": 0.0, "rms_fs": 0.0}
            return _save(state)
        if action == "restart":
            if body:
                raise ValueError("restart non accetta parametri")
            _close_stream(state.get("stream_session_id"))
            if state.get("stream_spec") and state.get("stream_session_id"):
                _SESSIONS[state["stream_session_id"]] = _open_stream(state["stream_spec"])
            state["engine"] = "running"
            state["transport"] = "ready" if state.get("render") else "empty"
            state["position_frames"] = 0
            state["play_started_at"] = None
            state["pcm_sink"] = {"frames_consumed": 0, "blocks_consumed": 0, "block_frames": 4096,
                                 "samples_observed": 0, "sum_squares": 0.0, "peak_fs": 0.0, "rms_fs": 0.0}
            return _save(state)
        if action == "route":
            if set(body) != {"apply"} or not isinstance(body.get("apply"), bool):
                raise ValueError("route richiede apply boolean")
            if body["apply"] and state.get("engine") != "running":
                raise ValueError("il motore Sandbox deve essere avviato")
            runtime = patchbay_runtime or {}
            if body["apply"] and not runtime.get("active"):
                raise ValueError("Patchbay virtuale non applicata: applicare prima il routing in Rack/Advanced")
            # Compile the data-path matrix now; an invalid graph fails closed and
            # leaves the persisted routing state untouched.
            compiled = compile_routing(runtime.get("graph")) if body["apply"] else None
            state["routing"] = {"active": bool(body["apply"]), "source": "patchbay-virtual-runtime",
                                 "runtime_updated_at": runtime.get("updated_at"),
                                 "graph": runtime.get("graph") if body["apply"] else None,
                                 "compiled": _compiled_state(compiled) if compiled is not None else None}
            return _save(state)
        raise ValueError("azione Engine Sandbox non riconosciuta")
