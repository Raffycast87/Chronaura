"""Measurable EQ x FIR headroom and safety policy for ChronAura (DSP-01).

Distinguishes strictly between:
- Absolute BIBO L1 bound (universal worst-case over all bounded inputs |x[n]| <= 1).
- Declared-input empirical peak safety (measured on specific declared test signals).
- Sample-peak guard (hard/soft ceiling, explicitly NOT a lookahead or true-peak limiter).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping, Sequence


def db_to_linear(db: float) -> float:
    return 10.0 ** (float(db) / 20.0)


def linear_to_db(linear: float) -> float:
    val = abs(float(linear))
    if val <= 0.0:
        return -math.inf
    return 20.0 * math.log10(val)


@dataclass(frozen=True)
class HeadroomPolicyResult:
    chain_id: str
    effective_gain_db: float
    combined_l1_bound: float
    required_bibo_gain_db: float
    bibo_absolute_safe: bool
    declared_input_peak_linear: float
    declared_input_peak_dbfs: float
    declared_input_safe: bool
    peak_guard_active: bool
    peak_guard_is_true_peak_limiter: bool
    classification: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "chain_id": self.chain_id,
            "effective_gain_db": self.effective_gain_db,
            "combined_l1_bound": self.combined_l1_bound,
            "required_bibo_gain_db": self.required_bibo_gain_db,
            "bibo_absolute_safe": self.bibo_absolute_safe,
            "declared_input_peak_linear": self.declared_input_peak_linear,
            "declared_input_peak_dbfs": self.declared_input_peak_dbfs,
            "declared_input_safe": self.declared_input_safe,
            "peak_guard_active": self.peak_guard_active,
            "peak_guard_is_true_peak_limiter": self.peak_guard_is_true_peak_limiter,
            "classification": self.classification,
        }


def evaluate_eq_fir_headroom_policy(
    *,
    chain_id: str,
    effective_gain_db: float,
    combined_l1_bound: float,
    declared_output_samples: Sequence[float] | None = None,
    peak_ceiling_linear: float = 1.0,
    peak_guard_enabled: bool = True,
) -> HeadroomPolicyResult:
    """Evaluate EQ x FIR headroom safety without claiming an unproven universal bound."""
    if not math.isfinite(effective_gain_db):
        raise ValueError("effective_gain_db must be finite")
    if not math.isfinite(combined_l1_bound) or combined_l1_bound <= 0.0:
        raise ValueError("combined_l1_bound must be positive and finite")
    if not math.isfinite(peak_ceiling_linear) or peak_ceiling_linear <= 0.0:
        raise ValueError("peak_ceiling_linear must be positive and finite")

    required_bibo_gain_db = -linear_to_db(combined_l1_bound)
    bibo_absolute_safe = effective_gain_db <= required_bibo_gain_db + 1e-12

    if declared_output_samples is not None and len(declared_output_samples) > 0:
        peak_lin = max(abs(float(s)) for s in declared_output_samples)
        if not math.isfinite(peak_lin):
            raise ValueError("declared_output_samples contains non-finite values")
    else:
        # Conservative fallback when no declared signal is supplied: use BIBO worst-case.
        peak_lin = db_to_linear(effective_gain_db) * combined_l1_bound

    peak_dbfs = linear_to_db(peak_lin)
    declared_input_safe = peak_lin <= peak_ceiling_linear + 1e-12

    if bibo_absolute_safe:
        classification = "BIBO_SAFE"
    elif declared_input_safe and peak_guard_enabled:
        classification = "DECLARED_INPUT_SAFE_WITH_GUARD"
    elif declared_input_safe:
        classification = "DECLARED_INPUT_SAFE_NO_GUARD"
    else:
        classification = "CLIPPING_RISK"

    return HeadroomPolicyResult(
        chain_id=chain_id,
        effective_gain_db=float(effective_gain_db),
        combined_l1_bound=float(combined_l1_bound),
        required_bibo_gain_db=float(required_bibo_gain_db),
        bibo_absolute_safe=bibo_absolute_safe,
        declared_input_peak_linear=float(peak_lin),
        declared_input_peak_dbfs=float(peak_dbfs),
        declared_input_safe=declared_input_safe,
        peak_guard_active=bool(peak_guard_enabled),
        peak_guard_is_true_peak_limiter=False,
        classification=classification,
    )


def evaluate_from_bound_report(report: Mapping[str, Any]) -> list[HeadroomPolicyResult]:
    """Evaluate all CAF chains in a phase5_eq_fir_headroom_bound report."""
    results: list[HeadroomPolicyResult] = []
    for entry in report.get("results", []):
        caf = str(entry["caf"])
        combined_l1 = float(entry["combined_eq_fir_l1_bound"])
        eff_gain = float(entry["current_default_effective_gain_db"])
        results.append(
            evaluate_eq_fir_headroom_policy(
                chain_id=caf,
                effective_gain_db=eff_gain,
                combined_l1_bound=combined_l1,
                declared_output_samples=None,
                peak_guard_enabled=True,
            )
        )
    return results
