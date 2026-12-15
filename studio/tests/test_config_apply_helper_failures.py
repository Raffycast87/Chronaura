"""Focused fail-closed contracts for the Studio control-helper boundary."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from unittest.mock import patch


STUDIO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STUDIO_ROOT))

from controllers.config_apply import ConfigApplyController


def _controller(tmp_path: Path) -> ConfigApplyController:
    helper = tmp_path / "chronaura-2.3-ctl"
    helper.write_text("#!/bin/sh\n", encoding="utf-8")
    return ConfigApplyController(
        staged_path=tmp_path / "staged.json",
        filter_catalog=tmp_path / "filters.json",
        allowed_modulators=set(),
        builtin_eq_profiles=set(),
        simulation_enabled_fn=lambda: False,
        resolve_audio_endpoint_fn=lambda _endpoint, _direction: None,
        imported_components_fn=lambda: {},
        persist_staged_patch_fn=lambda _patch: ({}, False, None),
        engine_control_helper_path=helper,
        service_name="chronaura-test.service",
        safety_fn=lambda: {"can_start": False},
        active_lab_jobs_fn=lambda: [],
        load_json_fn=lambda _path, default: default,
        parse_config_fn=lambda: {},
        canonical_profile_fn=lambda profile: profile,
        pcm_precision_supported_fn=lambda _bits, _container: True,
        config_write_lock=__import__("threading").RLock(),
    )


def test_engine_helper_timeout_returns_503_fail_closed(tmp_path):
    controller = _controller(tmp_path)
    timeout = subprocess.TimeoutExpired(["sudo", "-n", "helper", "stop"], 12)
    with patch("controllers.config_apply.shutil.which", return_value="fake-sudo"), patch(
        "controllers.config_apply.subprocess.run", side_effect=timeout
    ) as run:
        code, payload, content_type = controller._run_engine_helper("stop")

    assert code == 503
    assert payload["error"] == "control helper non disponibile"
    assert "timed out" in payload["detail"]
    assert content_type is None
    run.assert_called_once_with(
        ["fake-sudo", "-n", str(tmp_path / "chronaura-2.3-ctl"), "stop"],
        capture_output=True,
        text=True,
        timeout=12,
        check=False,
    )


def test_engine_helper_os_error_returns_503_fail_closed(tmp_path):
    controller = _controller(tmp_path)
    with patch("controllers.config_apply.shutil.which", return_value="fake-sudo"), patch(
        "controllers.config_apply.subprocess.run", side_effect=OSError("broker unavailable")
    ):
        code, payload, content_type = controller._run_engine_helper("stop")

    assert code == 503
    assert payload == {"error": "control helper non disponibile", "detail": "broker unavailable"}
    assert content_type is None