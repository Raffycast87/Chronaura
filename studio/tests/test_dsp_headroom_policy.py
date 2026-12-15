import json
import math
from pathlib import Path

import pytest

from studio.dsp_headroom_policy import (
    evaluate_eq_fir_headroom_policy,
    evaluate_from_bound_report,
)


REPO_ROOT = Path(__file__).resolve().parents[2]
HEADROOM_REPORT = REPO_ROOT / "dsp-evolution" / "lab_results" / "phase5_eq_fir_headroom_bound_latest.json"


def test_bibo_safe_when_gain_meets_l1_bound():
    res = evaluate_eq_fir_headroom_policy(
        chain_id="synthetic_bibo",
        effective_gain_db=-26.0,
        combined_l1_bound=18.866428877279628,
        declared_output_samples=[0.2, -0.35, 0.1],
        peak_guard_enabled=True,
    )
    assert res.bibo_absolute_safe is True
    assert res.declared_input_safe is True
    assert res.peak_guard_is_true_peak_limiter is False
    assert res.classification == "BIBO_SAFE"


def test_declared_input_safe_does_not_claim_bibo_bound():
    res = evaluate_eq_fir_headroom_policy(
        chain_id="x8_lin_1024.caf",
        effective_gain_db=-8.5,
        combined_l1_bound=13.55166371359967,
        declared_output_samples=[0.45, -0.82, 0.71],
        peak_guard_enabled=True,
    )
    assert res.bibo_absolute_safe is False
    assert res.declared_input_safe is True
    assert res.peak_guard_is_true_peak_limiter is False
    assert res.classification == "DECLARED_INPUT_SAFE_WITH_GUARD"


def test_clipping_risk_detected_when_declared_input_exceeds_ceiling():
    res = evaluate_eq_fir_headroom_policy(
        chain_id="x8_min_1024.caf",
        effective_gain_db=-8.5,
        combined_l1_bound=18.866428877279628,
        declared_output_samples=[0.5, 1.15, -0.9],
        peak_guard_enabled=True,
    )
    assert res.bibo_absolute_safe is False
    assert res.declared_input_safe is False
    assert res.classification == "CLIPPING_RISK"


def test_phase5_headroom_report_evaluated_conservatively():
    assert HEADROOM_REPORT.exists(), f"Missing report: {HEADROOM_REPORT}"
    report = json.loads(HEADROOM_REPORT.read_text(encoding="utf-8"))
    results = evaluate_from_bound_report(report)
    assert len(results) > 0
    for r in results:
        assert r.bibo_absolute_safe is False
        assert r.classification == "CLIPPING_RISK"
        assert r.required_bibo_gain_db < r.effective_gain_db
        assert r.peak_guard_is_true_peak_limiter is False


def test_rejects_non_finite_inputs():
    with pytest.raises(ValueError):
        evaluate_eq_fir_headroom_policy(
            chain_id="bad",
            effective_gain_db=math.nan,
            combined_l1_bound=2.0,
        )
