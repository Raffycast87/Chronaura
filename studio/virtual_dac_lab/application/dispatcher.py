"""Application use case: dispatch one already-validated offline job to a task."""
from __future__ import annotations
from pathlib import Path
from ..tasks.fir import design_filter
from ..tasks.eq import design_eq, design_eq_manual
from ..tasks.modulator import save_spec
from ..tasks.stimulus import generate_dither
from ..tasks.reference import register_source, digitize_reference
from ..tasks.e30 import audit_e30, design_e30_compensation
from ..tasks.render import render_wav
from ..tasks.render_cpp import render_cpp_wav
from ..tasks.validation import validate_candidate


def execute(kind: str, payload: dict, workspace: Path, project_root: Path, reference_root: Path) -> dict:
    """Execute a single offline task; this function must never be called by DSP Engine."""
    dispatch = {
        "fir.design": lambda: design_filter(payload, workspace, project_root),
        "eq.design": lambda: design_eq(payload, workspace),
        "eq.manual": lambda: design_eq_manual(payload, workspace),
        "modulator.spec": lambda: save_spec(payload, workspace),
        "dither.stimulus": lambda: generate_dither(payload, workspace),
        "reference.register": lambda: register_source(payload, workspace),
        "reference.digitize": lambda: digitize_reference(payload, workspace),
        "e30.audit": lambda: audit_e30(payload, workspace, reference_root),
        "e30.compensation": lambda: design_e30_compensation(payload, workspace),
        "render.wav": lambda: render_wav(payload, workspace),
        "render.cpp.wav": lambda: render_cpp_wav(payload, workspace),
        "validation.run": lambda: validate_candidate(payload, workspace),
    }
    handler = dispatch.get(kind)
    if handler is None:
        raise ValueError(f"job kind non implementato: {kind}")
    return handler()
