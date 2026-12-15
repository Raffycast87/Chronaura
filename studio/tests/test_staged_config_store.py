import json
from pathlib import Path

import pytest

from staged_config_store import atomic_json_write


def test_atomic_json_write_round_trips_and_replaces(tmp_path):
    target = tmp_path / "staged.json"
    target.write_text('{"old": true}\n', encoding="utf-8")
    payload = {"gain_db": -3.25, "bits": 24, "label": "ChronAura"}
    atomic_json_write(target, payload)
    assert json.loads(target.read_text(encoding="utf-8")) == payload
    assert not list(tmp_path.glob("*.tmp"))
    assert not list(tmp_path.glob(".*.tmp"))


def test_atomic_json_write_rejects_nonfinite_and_preserves_previous(tmp_path):
    target = tmp_path / "staged.json"
    target.write_text('{"stable": 1}\n', encoding="utf-8")
    with pytest.raises(ValueError):
        atomic_json_write(target, {"gain_db": float("nan")})
    assert json.loads(target.read_text(encoding="utf-8")) == {"stable": 1}
    assert not list(tmp_path.glob(".*.tmp"))


def test_atomic_json_write_creates_parent_directory(tmp_path):
    target = tmp_path / "nested" / "settings" / "staged.json"
    atomic_json_write(target, {"revision": 4})
    assert json.loads(target.read_text(encoding="utf-8")) == {"revision": 4}
