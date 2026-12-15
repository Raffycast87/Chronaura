from __future__ import annotations
import hashlib, json, struct
from pathlib import Path

import pytest
from virtual_dac_lab.domain.contracts import validate_job
from virtual_dac_lab.application.dispatcher import execute
import virtual_dac_lab.tasks.render_cpp as render_cpp


def _wav(path: Path):
    # Minimal stereo PCM16 RIFF with one silent frame.
    data = b"\x00\x00\x00\x00"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 2, 44100, 176400, 4, 16) + b"data" + struct.pack("<I", len(data)) + data)


def test_cpp_renderer_job_is_validated_dispatched_and_reported(tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    source = workspace / "sources" / "inbox" / "input.wav"
    _wav(source)
    candidate = workspace / "candidates" / "filters" / "filter-test-001"
    candidate.mkdir(parents=True)
    caf = candidate / "filter.caf"
    caf.write_bytes(b"CAF1" + b"\x00" * 32)
    digest = hashlib.sha256(caf.read_bytes()).hexdigest()
    (candidate / "candidate.json").write_text(json.dumps({"kind": "fir-caf", "file": "filter.caf", "sha256": digest}), encoding="utf-8")
    fake = tmp_path / "renderer"
    fake.write_text("fake", encoding="utf-8")
    fake.chmod(0o755)
    monkeypatch.setattr(render_cpp, "_renderer_path", lambda: fake)
    monkeypatch.setattr(render_cpp, "_run_stream_worker", lambda *args: {"worker": "chronaura_pcm_stream_worker", "bit_exact_against_renderer": True})

    def run(cmd, **kwargs):
        output = Path(cmd[2])
        _wav(output)
        return type("Proc", (), {"returncode": 0, "stdout": json.dumps({"status": "PASS", "headroom_postcondition": "PASS", "output_frames": 1}) + "\n", "stderr": ""})()
    monkeypatch.setattr(render_cpp.subprocess, "run", run)

    payload = validate_job("render.cpp.wav", {
        "input_relative_path": "sources/inbox/input.wav", "candidate_id": "filter-test-001",
        "headroom_db": 3, "eq": "off", "bits": 24, "dither": "tpdf"
    })
    result = execute("render.cpp.wav", payload, workspace, tmp_path, tmp_path)
    assert result["renderer"] == "chronaura_wav_renderer"
    assert result["engine_realtime"] is False and result["audio_device_opened"] is False
    assert result["stream_worker"]["bit_exact_against_renderer"] is True
    assert (workspace / result["output"]).is_file()
    report = workspace / "reports" / (result["render_id"] + ".json")
    assert json.loads(report.read_text(encoding="utf-8"))["cpp_metrics"]["status"] == "PASS"


def test_cpp_renderer_contract_rejects_traversal_and_unsupported_eq():
    base = {"input_relative_path": "sources/inbox/a.wav", "candidate_id": "filter-test-001", "headroom_db": 3}
    with pytest.raises(ValueError):
        validate_job("render.cpp.wav", {**base, "input_relative_path": "../secret.wav"})
    with pytest.raises(ValueError):
        validate_job("render.cpp.wav", {**base, "eq": "unknown"})
