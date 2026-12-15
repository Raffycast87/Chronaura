"""Unit tests: Patchbay routing as a real PCM transformation (control-plane).

Synthetic NumPy sine waves are quantized to the same interleaved stereo PCM32
layout the C++ worker emits, then driven through patchbay_routing
compile/apply. Pure data-path tests: no subprocess, no hardware, no C++ build.
The C++ worker pipe protocol is never touched by the routing step.
"""
from __future__ import annotations

import hashlib

import numpy as np
import pytest

from patchbay import DEFAULT_GRAPH, RUNTIME_SCHEMA
from patchbay_routing import (CompiledRouting, apply_routing, compile_routing,
                              db_to_linear, identity_routing)

_RATE_HZ = 48000
_FRAMES = 4800  # 100 ms: 440 Hz and 880 Hz complete an integer number of cycles
_SCALE = 2147483648.0


def _quantize(wave: np.ndarray) -> np.ndarray:
    return np.clip(np.rint(wave * _SCALE), -2147483648.0, 2147483647.0).astype("<i4")


def _sine(freq_hz: float, amplitude: float, frames: int = _FRAMES) -> np.ndarray:
    t = np.arange(frames, dtype=np.float64) / _RATE_HZ
    return _quantize(amplitude * np.sin(2.0 * np.pi * freq_hz * t))


def _stereo(left: np.ndarray, right: np.ndarray) -> bytes:
    return np.stack([left, right], axis=1).tobytes()


def _split(data: bytes) -> tuple[np.ndarray, np.ndarray]:
    frames = len(data) // 8
    block = np.frombuffer(data, dtype="<i4").reshape(frames, 2)
    return block[:, 0].copy(), block[:, 1].copy()


def _rms(samples: np.ndarray) -> float:
    values = samples.astype(np.float64)
    return float(np.sqrt(np.mean(values * values)))


def _tone_energy(samples: np.ndarray, freq_hz: float) -> float:
    """Goertzel-style single-bin magnitude: spectral proof that content moves."""
    n = np.arange(samples.size, dtype=np.float64)
    basis = np.exp(-2.0j * np.pi * freq_hz * n / _RATE_HZ)
    return float(abs(np.dot(samples.astype(np.float64), basis)))


def _graph_with_routing(connections: list) -> dict:
    return {**DEFAULT_GRAPH, "routing": {"connections": connections}}


_DEFAULT_PCM = (_sine(440.0, 0.5), _sine(880.0, 0.25))  # distinct per-channel tones

def test_identity_graph_without_routing_is_bit_exact():
    left, right = _DEFAULT_PCM
    data = _stereo(left, right)
    routing = compile_routing(DEFAULT_GRAPH)
    assert isinstance(routing, CompiledRouting) and routing.is_identity
    out = apply_routing(data, routing)
    assert out == data
    assert hashlib.sha256(out).hexdigest() == hashlib.sha256(data).hexdigest()


def test_reset_to_explicit_identity_is_bit_exact():
    left, right = _DEFAULT_PCM
    data = _stereo(left, right)
    explicit = _graph_with_routing([
        {"source_channel": 0, "destination_channel": 0},
        {"source_channel": 1, "destination_channel": 1},
    ])
    assert apply_routing(data, compile_routing(explicit)) == data
    assert apply_routing(data, identity_routing()) == data
    assert identity_routing().is_identity


def test_swap_l_r_really_moves_samples():
    left, right = _DEFAULT_PCM
    data = _stereo(left, right)
    swapped = _graph_with_routing([
        {"source_channel": 0, "destination_channel": 1},
        {"source_channel": 1, "destination_channel": 0},
    ])
    out_l, out_r = _split(apply_routing(data, compile_routing(swapped)))
    assert np.array_equal(out_l, right)
    assert np.array_equal(out_r, left)
    # Spectral proof: 880 Hz must now live on the left channel, 440 Hz on the right.
    assert _tone_energy(out_l, 880.0) > 100.0 * _tone_energy(out_l, 440.0)
    assert _tone_energy(out_r, 440.0) > 100.0 * _tone_energy(out_r, 880.0)


def test_mute_connection_yields_silent_channel():
    left, right = _DEFAULT_PCM
    data = _stereo(left, right)
    muted = _graph_with_routing([
        {"source_channel": 0, "destination_channel": 0},
        {"source_channel": 1, "destination_channel": 1, "mute": True},
    ])
    out_l, out_r = _split(apply_routing(data, compile_routing(muted)))
    assert np.array_equal(out_l, left)
    assert np.all(out_r == 0)


def test_full_mute_matches_silent_reference():
    data = _stereo(*_DEFAULT_PCM)
    silent = np.zeros((_FRAMES, 2), dtype="<i4").tobytes()
    all_muted = _graph_with_routing([
        {"source_channel": 0, "destination_channel": 0, "mute": True},
        {"source_channel": 1, "destination_channel": 1, "mute": True},
    ])
    out = apply_routing(data, compile_routing(all_muted))
    assert out == silent
    assert hashlib.sha256(out).hexdigest() == hashlib.sha256(silent).hexdigest()


def test_gain_db_minus_six_really_scales_samples():
    left, right = _DEFAULT_PCM
    data = _stereo(left, right)
    expected_gain = 10.0 ** (-6.02 / 20.0)
    assert expected_gain == pytest.approx(db_to_linear(-6.02))
    gained = _graph_with_routing([
        {"source_channel": 0, "destination_channel": 0, "gain_db": -6.02},
        {"source_channel": 1, "destination_channel": 1, "gain_db": -6.02},
    ])
    out_l, out_r = _split(apply_routing(data, compile_routing(gained)))
    assert out_l.tobytes() != left.tobytes()  # samples really changed
    assert out_r.tobytes() != right.tobytes()
    for before, after in ((left, out_l), (right, out_r)):
        rms_ratio = _rms(after) / _rms(before)
        peak_ratio = float(np.max(np.abs(after))) / float(np.max(np.abs(before)))
        assert rms_ratio == pytest.approx(expected_gain, rel=1e-6)
        assert peak_ratio == pytest.approx(expected_gain, rel=1e-6)


def test_db_to_linear_contract():
    assert db_to_linear(0.0) == 1.0
    assert db_to_linear(-6.02) == pytest.approx(10.0 ** (-6.02 / 20.0))
    with pytest.raises(ValueError):
        db_to_linear(float("nan"))


def test_disconnected_destination_channel_is_silent():
    left, right = _DEFAULT_PCM
    data = _stereo(left, right)
    partial = _graph_with_routing([{"source_channel": 0, "destination_channel": 0}])
    out_l, out_r = _split(apply_routing(data, compile_routing(partial)))
    assert np.array_equal(out_l, left)
    assert np.all(out_r == 0)


def test_empty_connections_disconnect_every_destination():
    data = _stereo(*_DEFAULT_PCM)
    out = apply_routing(data, compile_routing(_graph_with_routing([])))
    assert np.all(np.frombuffer(out, dtype="<i4") == 0)


@pytest.mark.parametrize("routing", [
    "identity",
    42,
    {"connections": "identity"},
    {"connections": {}},
    {"unknown_key": []},
    {"connections": [{"destination_channel": 0}]},
    {"connections": [{"source_channel": 0}]},
    {"connections": [{"source_channel": 0, "destination_channel": 2}]},
    {"connections": [{"source_channel": 2, "destination_channel": 0}]},
    {"connections": [{"source_channel": True, "destination_channel": 0}]},
    {"connections": [{"source_channel": 0, "destination_channel": 1.5}]},
    {"connections": [{"source_channel": 0, "destination_channel": 0, "gain_db": float("nan")}]},
    {"connections": [{"source_channel": 0, "destination_channel": 0, "gain_db": float("inf")}]},
    {"connections": [{"source_channel": 0, "destination_channel": 0, "gain_db": "-3"}]},
    {"connections": [{"source_channel": 0, "destination_channel": 0, "mute": "yes"}]},
    {"connections": [{"source_channel": 0, "destination_channel": 0, "extra": 1}]},
    {"connections": [{"source_channel": 0, "destination_channel": 0},
                     {"source_channel": 0, "destination_channel": 0}]},
])
def test_invalid_routing_fails_closed(routing):
    with pytest.raises(ValueError):
        compile_routing({**DEFAULT_GRAPH, "routing": routing})


def test_compile_rejects_invalid_graphs():
    with pytest.raises(ValueError):
        compile_routing("not-a-graph")
    with pytest.raises(ValueError):
        compile_routing({"schema": "other/1"})
    with pytest.raises(ValueError):
        compile_routing({**DEFAULT_GRAPH, "destination": None})
    mismatched = {**DEFAULT_GRAPH,
                  "destination": {**DEFAULT_GRAPH["destination"], "channels": 1}}
    with pytest.raises(ValueError):
        compile_routing(mismatched)
    non_stereo = {**DEFAULT_GRAPH,
                  "source": {**DEFAULT_GRAPH["source"], "channels": 8},
                  "destination": {**DEFAULT_GRAPH["destination"], "channels": 8}}
    with pytest.raises(ValueError):
        compile_routing(non_stereo)
    string_channels = {**DEFAULT_GRAPH,
                       "source": {**DEFAULT_GRAPH["source"], "channels": "2"}}
    with pytest.raises(ValueError):
        compile_routing(string_channels)


def test_runtime_payload_with_inner_graph_compiles():
    left, right = _DEFAULT_PCM
    data = _stereo(left, right)
    inner = _graph_with_routing([
        {"source_channel": 1, "destination_channel": 0},
        {"source_channel": 0, "destination_channel": 1},
    ])
    runtime = {"schema": RUNTIME_SCHEMA, "active": True, "graph": inner}
    assert not compile_routing(runtime).is_identity
    out_l, out_r = _split(apply_routing(data, compile_routing(runtime)))
    assert np.array_equal(out_l, right)
    assert np.array_equal(out_r, left)


def test_apply_rejects_misaligned_or_foreign_payload():
    routing = compile_routing(DEFAULT_GRAPH)
    baseline = _stereo(*_DEFAULT_PCM)
    assert apply_routing(b"", routing) == b""
    assert apply_routing(memoryview(baseline), routing) == baseline
    with pytest.raises(ValueError):
        apply_routing(b"\x00" * 7, routing)
    with pytest.raises(ValueError):
        apply_routing("not-bytes", routing)


def test_apply_rejects_non_stereo_compiled_routing():
    mono = CompiledRouting(1, 1, ((0, 0, 1.0),))
    with pytest.raises(ValueError):
        apply_routing(b"\x00" * 16, mono)
# ---------------------------------------------------------------------------
# End-to-end tests: real PcmStreamSession + fake Python worker through the
# Sandbox engine. The worker speaks the exact C++ pipe protocol
# ([uint32_le frame_count][stereo float64_le] -> continuous stereo PCM32 LE),
# so patchbay_routing is proven to rewrite the worker's samples inside
# simulation_engine._advance(), AFTER the worker and BEFORE the sink metrics.
# ---------------------------------------------------------------------------
import sys
import time
import wave
from pathlib import Path

import simulation_engine as engine
from pcm_stream_session import PcmStreamSession

_WORKER_SRC = r'''#!/usr/bin/env python3
import struct, sys
src = sys.stdin.buffer
out = sys.stdout.buffer
while True:
    h = src.read(4)
    if not h: break
    if len(h) != 4: raise SystemExit(3)
    n = struct.unpack("<I", h)[0]
    raw = src.read(n * 16)
    if len(raw) != n * 16: raise SystemExit(4)
    values = struct.unpack("<" + "d" * (n * 2), raw)
    out.write(b"".join(struct.pack("<i", max(-2147483648, min(2147483647, int(x * 2147483647)))) for x in values))
    out.flush()
'''

_ERROR_WORKER_SRC = "import sys\nraise SystemExit(7)\n"

_E2E_FRAMES = 512
_E2E_RATE = 48000


def _write_tone_wav(path: Path, frames: int, rate: int) -> None:
    left = _sine(440.0, 0.5, frames)
    right = _sine(880.0, 0.25, frames)
    inter = np.empty(frames * 2, dtype="<i4")
    inter[0::2] = left
    inter[1::2] = right
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(4)
        wav.setframerate(rate)
        wav.writeframes(inter.tobytes())


def _wait_reader_done(session: PcmStreamSession, timeout: float = 8.0) -> None:
    deadline = time.monotonic() + timeout
    while session._reader.is_alive() and time.monotonic() < deadline:
        time.sleep(0.005)
    assert not session._reader.is_alive(), "worker reader non ha terminato"


def _reference_raw(workspace: Path, worker: Path, frames: int) -> bytes:
    """Un-routed PCM the engine session produces, via an identical worker run."""
    ref = PcmStreamSession([sys.executable, str(worker)], workspace / "tone.wav")
    try:
        _wait_reader_done(ref)
        return ref.read_frames(frames)
    finally:
        ref.close()


def _pcm_rms(data: bytes) -> float:
    values = np.frombuffer(data, dtype="<i4").astype(np.float64) / _SCALE
    return float(np.sqrt(np.mean(values * values))) if values.size else 0.0


def _engine_e2e(tmp_path, monkeypatch, graph, *, frames=_E2E_FRAMES, rate=_E2E_RATE,
                worker_src=_WORKER_SRC):
    """Wire a real PcmStreamSession (fake worker) into the Sandbox engine."""
    monkeypatch.setenv("CHRONAURA_SIM_ENGINE_STATE", str(tmp_path / "session.json"))
    worker = tmp_path / "worker.py"
    worker.write_text(worker_src, encoding="utf-8")
    workspace = tmp_path / "workspace"

    def fake_render(payload, ws):
        ws = Path(ws)
        ws.mkdir(parents=True, exist_ok=True)
        _write_tone_wav(ws / "tone.wav", frames, rate)
        return {"input": "sources/in.wav", "input_sha256": "a" * 64,
                "output": "tone.wav", "output_sha256": "b" * 64,
                "renderer": "chronaura_wav_renderer", "render_id": "render-e2e",
                "stream_worker": {"worker": "fake", "bit_exact_against_renderer": True},
                "cpp_metrics": {"status": "PASS", "output_frames": frames,
                                "output_sample_rate_hz": rate}}

    monkeypatch.setattr(engine, "render_cpp_wav", fake_render)
    monkeypatch.setattr(engine, "_stream_spec", lambda payload, result, ws: {
        "source": str((Path(ws) / result["output"]).resolve()),
        "caf": str(Path(ws) / "unused.caf"), "worker": str(worker),
        "eq": "off", "gain": 0.0, "bits": 24, "dither": "tpdf"})
    monkeypatch.setattr(engine, "_open_stream", lambda spec: PcmStreamSession(
        [sys.executable, spec["worker"], spec["caf"], spec["eq"], str(spec["gain"]),
         str(spec["bits"]), spec["dither"]],
        spec["source"]))

    engine.command("start", {}, workspace)
    engine.command("load", {"input_relative_path": "sources/in.wav", "candidate_id": "filter-e2e",
                            "headroom_db": 3, "eq": "off", "bits": 24, "dither": "tpdf"}, workspace)
    engine.command("route", {"apply": True}, workspace,
                   {"active": True, "updated_at": "e2e", "graph": graph})
    now = [2000.0]
    monkeypatch.setattr(engine.time, "time", lambda: now[0])
    engine.command("play", {}, workspace)
    now[0] += 10.0  # budget copre l'intero render in un solo snapshot
    return workspace, worker, frames, now


def _finish(workspace: Path, frames: int) -> dict:
    """Wait for the worker to drain, then consume everything in one chunk."""
    session = engine._SESSIONS["render-e2e"]
    _wait_reader_done(session)
    return engine.snapshot()


def test_e2e_swap_routing_really_rewrites_pcm_sink(tmp_path, monkeypatch):
    swap = _graph_with_routing([
        {"source_channel": 0, "destination_channel": 1},
        {"source_channel": 1, "destination_channel": 0},
    ])
    workspace, worker, frames, now = _engine_e2e(tmp_path, monkeypatch, swap)
    try:
        snap = _finish(workspace, frames)
        raw = _reference_raw(workspace, worker, frames)
        expected = apply_routing(raw, compile_routing(swap))
        assert snap["routing"]["active"] is True
        assert snap["routing"]["compiled"]["connections"]  # matrix persisted
        assert snap["pcm_sink"]["frames_consumed"] == frames
        assert expected != raw  # swap really moves samples
        assert snap["pcm_sink"]["last_chunk_sha256"] == hashlib.sha256(expected).hexdigest()
        assert snap["pcm_sink"]["last_chunk_sha256"] != hashlib.sha256(raw).hexdigest()
    finally:
        engine.command("stop", {}, workspace)


def test_e2e_gain_scales_pcm_sink_rms(tmp_path, monkeypatch):
    gain_db = -6.02
    gained = _graph_with_routing([
        {"source_channel": 0, "destination_channel": 0, "gain_db": gain_db},
        {"source_channel": 1, "destination_channel": 1, "gain_db": gain_db},
    ])
    workspace, worker, frames, now = _engine_e2e(tmp_path, monkeypatch, gained)
    try:
        snap = _finish(workspace, frames)
        raw = _reference_raw(workspace, worker, frames)
        expected = apply_routing(raw, compile_routing(gained))
        assert snap["pcm_sink"]["rms_fs"] == pytest.approx(_pcm_rms(raw) * db_to_linear(gain_db), rel=1e-6)
        assert snap["pcm_sink"]["last_chunk_sha256"] == hashlib.sha256(expected).hexdigest()
    finally:
        engine.command("stop", {}, workspace)


def test_e2e_full_mute_silences_pcm_sink(tmp_path, monkeypatch):
    muted = _graph_with_routing([
        {"source_channel": 0, "destination_channel": 0, "mute": True},
        {"source_channel": 1, "destination_channel": 1, "mute": True},
    ])
    workspace, worker, frames, now = _engine_e2e(tmp_path, monkeypatch, muted)
    try:
        snap = _finish(workspace, frames)
        silent = b"\x00" * (frames * 8)
        assert snap["pcm_sink"]["peak_fs"] == 0.0
        assert snap["pcm_sink"]["rms_fs"] == 0.0
        assert snap["pcm_sink"]["last_chunk_sha256"] == hashlib.sha256(silent).hexdigest()
    finally:
        engine.command("stop", {}, workspace)


def test_e2e_empty_connections_disconnect_yields_silence(tmp_path, monkeypatch):
    disconnected = _graph_with_routing([])
    workspace, worker, frames, now = _engine_e2e(tmp_path, monkeypatch, disconnected)
    try:
        snap = _finish(workspace, frames)
        assert snap["pcm_sink"]["peak_fs"] == 0.0
        assert snap["pcm_sink"]["rms_fs"] == 0.0
        assert snap["pcm_sink"]["last_chunk_sha256"] == hashlib.sha256(b"\x00" * (frames * 8)).hexdigest()
    finally:
        engine.command("stop", {}, workspace)


def test_e2e_stop_resets_sink_and_closes_session(tmp_path, monkeypatch):
    swap = _graph_with_routing([
        {"source_channel": 0, "destination_channel": 1},
        {"source_channel": 1, "destination_channel": 0},
    ])
    workspace, worker, frames, now = _engine_e2e(tmp_path, monkeypatch, swap)
    try:
        snap = _finish(workspace, frames)
        assert snap["pcm_sink"]["frames_consumed"] == frames
        assert "render-e2e" in engine._SESSIONS
        stopped = engine.command("stop", {}, workspace)
        assert stopped["engine"] == "stopped"
        assert stopped["pcm_sink"]["frames_consumed"] == 0
        assert "last_chunk_sha256" not in stopped["pcm_sink"]
        assert "render-e2e" not in engine._SESSIONS
    finally:
        engine.command("stop", {}, workspace)


def test_e2e_worker_disconnect_reports_transport_error(tmp_path, monkeypatch):
    workspace, worker, frames, now = _engine_e2e(
        tmp_path, monkeypatch, DEFAULT_GRAPH, worker_src=_ERROR_WORKER_SRC)
    try:
        session = engine._SESSIONS["render-e2e"]
        deadline = time.monotonic() + 8.0
        while session.error is None and time.monotonic() < deadline:
            time.sleep(0.005)
        snap = engine.snapshot()
        assert snap["transport"] == "error"
        assert "sessione PCM" in snap["transport_error"]
    finally:
        engine.command("stop", {}, workspace)


def test_e2e_route_invalid_graph_fails_closed(tmp_path, monkeypatch):
    monkeypatch.setenv("CHRONAURA_SIM_ENGINE_STATE", str(tmp_path / "session.json"))
    workspace = tmp_path / "workspace"

    def fake_render(payload, ws):
        ws = Path(ws)
        ws.mkdir(parents=True, exist_ok=True)
        _write_tone_wav(ws / "tone.wav", 64, _E2E_RATE)
        return {"input": "sources/in.wav", "input_sha256": "a" * 64,
                "output": "tone.wav", "output_sha256": "b" * 64,
                "renderer": "chronaura_wav_renderer", "render_id": "render-fc",
                "cpp_metrics": {"status": "PASS", "output_frames": 64,
                                "output_sample_rate_hz": _E2E_RATE}}

    monkeypatch.setattr(engine, "render_cpp_wav", fake_render)
    engine.command("start", {}, workspace)
    engine.command("load", {"input_relative_path": "sources/in.wav", "candidate_id": "filter-fc"}, workspace)
    try:
        with pytest.raises(ValueError):
            engine.command("route", {"apply": True}, workspace,
                           {"active": True, "graph": {"schema": "other/1"}})
        snap = engine.snapshot()
        assert snap["routing"]["active"] is False
        assert snap["routing"].get("compiled") is None
    finally:
        engine.command("stop", {}, workspace)
