from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys

import pytest

STUDIO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STUDIO_ROOT))

from virtual_dac_lab.domain.contracts import validate_job
from virtual_dac_lab.application.dispatcher import execute
from virtual_dac_lab.domain.manifest import verify_manifest


def _bands():
    return [
        {"type": "peaking", "f": 80, "gain_db": 2.0, "q": 0.8},
        {"type": "peaking", "f": 1000, "gain_db": -1.5, "q": 1.0},
        {"type": "highshelf", "f": 8000, "gain_db": 1.0, "q": 0.707},
    ]


def test_manual_eq_job_produces_quarantined_caeq_candidate(tmp_path):
    (tmp_path / "exports").mkdir(parents=True, exist_ok=True)
    payload = validate_job("eq.manual", {
        "name": "Test EQ Manuale",
        "sample_rate": 44100,
        "bands": _bands(),
        "source_label": "pytest deterministic fixture",
    })
    result = execute("eq.manual", payload, tmp_path, STUDIO_ROOT.parent, STUDIO_ROOT.parent)

    assert result["kind"] == "parametric-eq"
    assert result["runtime_eligible"] is False
    assert result["state"] == "MODEL_DRAFT"
    assert result["phase_available"] is False
    assert result["report"]["band_count"] == 3
    curve = result["report"]["response_curve"]
    assert len(curve["frequency_hz"]) == len(curve["magnitude_db"]) == 121
    assert curve["frequency_hz"][0] == pytest.approx(20.0)
    assert curve["frequency_hz"][-1] == pytest.approx(min(20000.0, 44100 * 0.45))
    assert all(a < b for a, b in zip(curve["frequency_hz"], curve["frequency_hz"][1:]))
    assert all(abs(x) < 100 for x in curve["magnitude_db"])

    folder = tmp_path / "candidates" / "eq" / result["candidate_id"]
    caeq = folder / result["caeq_file"]
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    meta = json.loads((folder / "candidate.json").read_text(encoding="utf-8"))
    sha = hashlib.sha256(caeq.read_bytes()).hexdigest()
    assert sha == result["caeq_sha256"] == meta["caeq_sha256"]
    assert manifest["component_type"] == "parametric-eq"
    assert manifest["artifact"]["sha256"] == sha
    assert manifest["runtime_policy"]["runtime_eligible"] is False
    assert manifest["runtime_policy"]["approval_state"] == "quarantined"
    assert verify_manifest(folder, manifest)["passed"] is True
    assert result["export"]["size_bytes"] > 0
    assert (tmp_path / "exports" / result["export"]["filename"]).is_file()


def test_manual_eq_contract_rejects_unsupported_or_unsafe_bands():
    base = {"name": "Test EQ", "sample_rate": 44100, "bands": _bands()}
    with pytest.raises(ValueError, match="12 bande"):
        validate_job("eq.manual", {**base, "bands": _bands() * 5})
    with pytest.raises(ValueError, match="fuori range"):
        validate_job("eq.manual", {**base, "bands": [{"type": "peaking", "f": 25000, "gain_db": 2, "q": 1}]})
    with pytest.raises(ValueError, match="highpass non usa gain"):
        validate_job("eq.manual", {**base, "bands": [{"type": "highpass", "f": 100, "gain_db": 2, "q": 0.707}]})
    with pytest.raises(ValueError, match="tipi CAEQ1 supportati"):
        validate_job("eq.manual", {**base, "bands": [{"type": "lowpass", "f": 1000, "gain_db": 0, "q": 0.707}]})


def test_manual_eq_lab_contract_is_offline_only():
    html = (STUDIO_ROOT / "index.html").read_text(encoding="utf-8")
    js = (STUDIO_ROOT / "assets" / "js" / "studio.js").read_text(encoding="utf-8")
    assert 'vdlSubmit(\'eq.manual\'' in js
    assert 'runtime_eligible":False' in (STUDIO_ROOT / "virtual_dac_lab" / "tasks" / "eq.py").read_text(encoding="utf-8")
    assert "OFFLINE" in html and "non cambia l’Engine" in html
    assert "Noise Reduction indipendente" in html
    assert "Prototipo MMSE log · Sandbox offline, runtime non integrato" in js
