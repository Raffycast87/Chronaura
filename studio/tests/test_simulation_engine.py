from __future__ import annotations

import json
import wave
from pathlib import Path

import pytest

import simulation_engine as engine
from patchbay import DEFAULT_GRAPH


def _pcm_artifact(workspace: Path, relative: str, frames: int, rate: int) -> None:
    target = workspace / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(target), "wb") as out:
        out.setnchannels(2)
        out.setsampwidth(4)
        out.setframerate(rate)
        out.writeframes(b"\x00" * frames * 8)


def test_sandbox_engine_lifecycle_runs_cpp_renderer_and_never_opens_audio(tmp_path, monkeypatch):
    monkeypatch.setenv("CHRONAURA_SIM_ENGINE_STATE", str(tmp_path / "session.json"))
    source = tmp_path / "workspace" / "sources" / "inbox" / "tone.wav"
    source.parent.mkdir(parents=True)
    source.write_bytes(b"RIFF" + b"\x00" * 40)
    calls = []

    def fake_render(payload, workspace):
        calls.append((payload, workspace))
        _pcm_artifact(workspace, "renders/render-test.wav", 4800000, 176400)
        return {
            "input": "sources/inbox/tone.wav", "input_sha256": "a" * 64,
            "output": "renders/render-test.wav", "output_sha256": "b" * 64,
            "renderer": "chronaura_wav_renderer", "render_id": "render-test",
            "stream_worker": {"worker": "chronaura_pcm_stream_worker", "bit_exact_against_renderer": True},
            "cpp_metrics": {"status": "PASS", "output_frames": 4800000, "output_sample_rate_hz": 176400},
        }

    monkeypatch.setattr(engine, "render_cpp_wav", fake_render)
    workspace = tmp_path / "workspace"
    session = engine.command("start", {}, workspace)
    assert session["engine"] == "running"
    session = engine.command("load", {
        "input_relative_path": "sources/inbox/tone.wav", "candidate_id": "filter-test-001",
        "headroom_db": 3, "eq": "off", "bits": 24, "dither": "tpdf",
    }, workspace)
    assert session["transport"] == "ready"
    assert session["dsp_backend"].startswith("C++ PCM block worker")
    assert session["audio_device_opened"] is False
    assert len(calls) == 1
    assert session["transport_backend"].startswith("PCM32 virtual sink")
    assert "pcm_sink_path" not in session
    route = {"active": True, "updated_at": "test", "graph": DEFAULT_GRAPH}
    engine.command("route", {"apply": True}, workspace, route)
    now = [10.0]
    monkeypatch.setattr(engine.time, "time", lambda: now[0])
    assert engine.command("play", {}, workspace)["transport"] == "playing"
    now[0] = 10.125
    consumed = engine.snapshot()
    assert consumed["position_frames"] == 22050
    assert consumed["pcm_sink"]["frames_consumed"] == 22050
    assert consumed["pcm_sink"]["blocks_consumed"] == 6
    assert consumed["pcm_sink"]["samples_observed"] == 44100
    assert consumed["pcm_sink"]["peak_fs"] == 0.0
    assert consumed["pcm_sink"]["rms_fs"] == 0.0
    assert engine.command("pause", {}, workspace)["transport"] == "paused"
    session = engine.snapshot()
    assert session["routing"]["active"] is True
    assert engine.command("stop", {}, workspace)["engine"] == "stopped"
    restarted = engine.command("restart", {}, workspace)
    assert restarted["engine"] == "running" and restarted["transport"] == "ready"
    assert restarted["native_engine_touched"] is False


def test_sandbox_engine_requires_running_session_and_applied_route(tmp_path, monkeypatch):
    monkeypatch.setenv("CHRONAURA_SIM_ENGINE_STATE", str(tmp_path / "session.json"))
    with pytest.raises(ValueError, match="avviare"):
        engine.command("load", {"input_relative_path": "x.wav", "candidate_id": "filter-001"}, tmp_path)
    engine.command("start", {}, tmp_path)

    def fake_render(payload, workspace):
        _pcm_artifact(workspace, "renders/route-gate.wav", 32, 48000)
        return {
            "input": "sources/in.wav", "input_sha256": "a" * 64,
            "output": "renders/route-gate.wav", "output_sha256": "b" * 64,
            "renderer": "chronaura_wav_renderer", "render_id": "route-gate",
            "cpp_metrics": {"status": "PASS", "output_frames": 32, "output_rate": 48000},
        }

    monkeypatch.setattr(engine, "render_cpp_wav", fake_render)
    engine.command("load", {"input_relative_path": "sources/in.wav", "candidate_id": "filter-001"}, tmp_path)
    with pytest.raises(ValueError, match="routing Patchbay"):
        engine.command("play", {}, tmp_path)
    with pytest.raises(ValueError, match="Patchbay virtuale"):
        engine.command("route", {"apply": True}, tmp_path, {"active": False})


def test_transport_clock_advances_without_double_counting_and_ends(tmp_path, monkeypatch):
    monkeypatch.setenv("CHRONAURA_SIM_ENGINE_STATE", str(tmp_path / "clock.json"))
    now = [1000.0]
    monkeypatch.setattr(engine.time, "time", lambda: now[0])
    workspace = tmp_path / "workspace"
    engine.command("start", {}, workspace)

    def fake_render(payload, workspace):
        _pcm_artifact(workspace, "renders/render-clock.wav", 48000, 48000)
        return {
            "input": "sources/inbox/tone.wav", "input_sha256": "a" * 64,
            "output": "renders/render-clock.wav", "output_sha256": "b" * 64,
            "renderer": "chronaura_wav_renderer", "render_id": "render-clock",
            "cpp_metrics": {"status": "PASS", "output_frames": 48000, "output_sample_rate_hz": 48000},
        }

    monkeypatch.setattr(engine, "render_cpp_wav", fake_render)
    engine.command("load", {"input_relative_path": "sources/inbox/tone.wav", "candidate_id": "filter-001"}, workspace)
    engine.command("route", {"apply": True}, workspace, {"active": True, "updated_at": "test", "graph": DEFAULT_GRAPH})
    engine.command("play", {}, workspace)
    now[0] += 0.25
    first = engine.snapshot()
    assert first["position_frames"] == 12000
    now[0] += 0.25
    second = engine.snapshot()
    assert second["position_frames"] == 24000
    assert second["progress"] == pytest.approx(0.5)
    paused = engine.command("pause", {}, workspace)
    assert paused["transport"] == "paused"
    frozen_at = paused["position_frames"]
    now[0] += 1.0
    assert engine.snapshot()["position_frames"] == frozen_at
    engine.command("play", {}, workspace)
    now[0] += 0.6
    ended = engine.snapshot()
    assert ended["transport"] == "ended"
    assert ended["position_frames"] == 48000
    assert ended["progress"] == 1.0


def test_virtual_sink_rejects_non_pcm32_and_reads_bounded_blocks(tmp_path):
    from pcm_virtual_sink import consume_pcm32, PcmVirtualSinkError
    path = tmp_path / "audio.wav"
    _pcm_artifact(tmp_path, "audio.wav", 10000, 96000)
    result = consume_pcm32(path, 0, 9000, 96000, block_frames=4096)
    assert result["frames_consumed"] == 9000
    assert result["blocks_consumed"] == 3
    assert result["eof"] is False
    with pytest.raises(PcmVirtualSinkError, match="formato PCM"):
        consume_pcm32(path, 0, 10, 48000)


def test_load_rejects_renderer_metadata_that_disagrees_with_pcm_file(tmp_path, monkeypatch):
    monkeypatch.setenv("CHRONAURA_SIM_ENGINE_STATE", str(tmp_path / "mismatch.json"))
    workspace = tmp_path / "workspace"
    engine.command("start", {}, workspace)

    def fake_render(payload, workspace):
        _pcm_artifact(workspace, "renders/mismatch.wav", 100, 48000)
        return {
            "input": "sources/in.wav", "input_sha256": "a" * 64,
            "output": "renders/mismatch.wav", "output_sha256": "b" * 64,
            "renderer": "chronaura_wav_renderer", "render_id": "mismatch",
            "cpp_metrics": {"status": "PASS", "output_frames": 101, "output_sample_rate_hz": 48000},
        }

    monkeypatch.setattr(engine, "render_cpp_wav", fake_render)
    with pytest.raises(ValueError, match="non coerente"):
        engine.command("load", {"input_relative_path": "sources/in.wav", "candidate_id": "filter-001"}, workspace)


def test_virtual_sink_measures_the_actual_pcm32_samples(tmp_path):
    import hashlib
    import struct
    from pcm_virtual_sink import consume_pcm32

    path = tmp_path / "known.wav"
    frames = [(1 << 30, -(1 << 30)), (0, 0), (1 << 31 - 1, -(1 << 31))]
    payload = b"".join(struct.pack("<ii", left, right) for left, right in frames)
    with wave.open(str(path), "wb") as out:
        out.setnchannels(2)
        out.setsampwidth(4)
        out.setframerate(48000)
        out.writeframes(payload)

    result = consume_pcm32(path, 0, len(frames), 48000, block_frames=2)
    expected_peak = (1 << 31) / 2147483648.0
    expected_rms = (sum((sample / 2147483648.0) ** 2 for pair in frames for sample in pair) / 6) ** 0.5
    assert result["frames_consumed"] == 3
    assert result["blocks_consumed"] == 2
    assert result["sample_count"] == 6
    assert result["peak_fs"] == expected_peak
    assert result["rms_fs"] == pytest.approx(expected_rms)
    assert result["sha256"] == hashlib.sha256(payload).hexdigest()


def test_load_accepts_cpp_renderer_output_rate_contract(tmp_path, monkeypatch):
    monkeypatch.setenv("CHRONAURA_SIM_ENGINE_STATE", str(tmp_path / "output-rate.json"))
    workspace = tmp_path / "workspace"
    engine.command("start", {}, workspace)

    def fake_render(payload, workspace):
        _pcm_artifact(workspace, "renders/output-rate.wav", 2048, 352800)
        return {
            "input": "sources/in.wav", "input_sha256": "a" * 64,
            "output": "renders/output-rate.wav", "output_sha256": "b" * 64,
            "renderer": "chronaura_wav_renderer", "render_id": "output-rate",
            "cpp_metrics": {"status": "PASS", "output_frames": 2048, "output_rate": 352800},
        }

    monkeypatch.setattr(engine, "render_cpp_wav", fake_render)
    loaded = engine.command("load", {
        "input_relative_path": "sources/in.wav", "candidate_id": "filter-001",
    }, workspace)
    assert loaded["sample_rate_hz"] == 352800
    assert loaded["output_frames"] == 2048
    assert loaded["transport"] == "ready"
