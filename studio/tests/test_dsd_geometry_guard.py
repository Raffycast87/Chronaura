from __future__ import annotations

import json
from pathlib import Path
import sys

STUDIO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STUDIO_ROOT))

import server


def _catalog(path: Path):
    path.write_text(json.dumps({"filters": {
        "x8_valid.caf": {"fs_in": 44100, "fs_out": 352800, "oversampling": 8},
        "x16_valid.caf": {"fs_in": 44100, "fs_out": 705600, "oversampling": 16},
        "x4_invalid.caf": {"fs_in": 44100, "fs_out": 176400, "oversampling": 4},
        "bad_metadata.caf": {"fs_in": 44100, "fs_out": 352800, "oversampling": 16},
    }}), encoding="utf-8")


def test_dsd256_geometry_accepts_only_supported_fir_output_rates(tmp_path, monkeypatch):
    catalog = tmp_path / "catalog.json"
    _catalog(catalog)
    monkeypatch.setattr(server, "FILTER_CATALOG", catalog)
    monkeypatch.setattr(server, "imported_components", lambda: {"filters": []})

    assert server.evaluate_dsd_fir_geometry({"path_mode": "fir", "output_mode": "dsd256", "filter": "x8_valid.caf"})["state"] == "compatible"
    assert server.evaluate_dsd_fir_geometry({"path_mode": "fir", "output_mode": "dsd256", "filter": "x16_valid.caf"})["state"] == "compatible"
    rejected = server.evaluate_dsd_fir_geometry({"path_mode": "fir", "output_mode": "dsd256", "filter": "x4_invalid.caf"})
    assert rejected["state"] == "blocked" and "176400" in rejected["reason"]
    assert server.evaluate_dsd_fir_geometry({"path_mode": "fir", "output_mode": "dsd256", "filter": "missing.caf"})["state"] == "blocked"
    # Direct 1:1 is admitted only at native rates that reach the DSD256 clock.
    for rate in (44100, 88200, 176400):
        direct = server.evaluate_dsd_fir_geometry({"path_mode": "direct", "output_mode": "dsd256", "capture_rate": rate})
        assert direct["state"] == "compatible" and direct["path"] == "direct_1to1" and direct["encoder_input_rate_hz"] == rate
    for bad_rate in (48000, 96000, 352800, None):
        assert server.evaluate_dsd_fir_geometry({"path_mode": "direct", "output_mode": "dsd256", "capture_rate": bad_rate})["state"] == "blocked"
    assert server.evaluate_dsd_fir_geometry({"path_mode": "pcm_direct", "output_mode": "dsd256", "capture_rate": 44100})["state"] == "blocked"


def test_staged_dsd_geometry_guard_is_fail_closed_and_non_destructive(tmp_path, monkeypatch):
    catalog = tmp_path / "catalog.json"
    _catalog(catalog)
    staged = tmp_path / "staged.json"
    monkeypatch.setattr(server, "FILTER_CATALOG", catalog)
    monkeypatch.setattr(server, "STAGED_PATH", staged)
    monkeypatch.setattr(server, "simulation_state", lambda: {"enabled": False})
    monkeypatch.setattr(server, "parse_config", lambda: {
        "path_mode": "fir", "output_mode": "pcm", "filter": "x8_valid.caf",
        "bits": "24", "pcm_container_bits": "32",
    })
    monkeypatch.setattr(server, "imported_components", lambda: {"filters": []})

    saved, is_sim, error = server.persist_staged_patch({"path_mode": "fir", "output_mode": "dsd256", "filter": "x8_valid.caf"})
    assert error is None and saved["output_mode"] == "dsd256" and is_sim is False
    before = staged.read_bytes()

    rejected, is_sim, error = server.persist_staged_patch({"filter": "x4_invalid.caf"})
    assert rejected is None and is_sim is False
    assert "176400" in error
    assert staged.read_bytes() == before

    # Direct 1:1 -> DSD256 round-trips at a native rate; an invalid family
    # rate (48000 Hz) is rejected without touching the staged file.
    saved, is_sim, error = server.persist_staged_patch({"path_mode": "direct", "output_mode": "dsd256", "capture_rate": 44100, "dsd_modulator": "ca.ref.05"})
    assert error is None and saved["path_mode"] == "direct" and saved["output_mode"] == "dsd256" and is_sim is False
    before = staged.read_bytes()
    rejected, is_sim, error = server.persist_staged_patch({"path_mode": "direct", "output_mode": "dsd256", "capture_rate": 48000})
    assert rejected is None and is_sim is False and "capture_rate" in error
    assert staged.read_bytes() == before
