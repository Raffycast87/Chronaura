from pathlib import Path

from configuration_manager import parse_config_file, parse_config_text


def test_parse_config_text_preserves_existing_key_value_rules():
    raw = "\n# ignored\n audio_backend = alsa # note\npath_mode=direct\nmalformed\n=blank-key\n"
    assert parse_config_text(raw) == {"audio_backend": "alsa", "path_mode": "direct", "": "blank-key"}


def test_missing_file_returns_empty_config(tmp_path):
    assert parse_config_file(tmp_path / "missing.conf") == {}


def test_file_parsing_matches_text_parser(tmp_path):
    p = tmp_path / "engine.conf"
    p.write_text("bits=24\nfilter=demo.caf\n")
    assert parse_config_file(p) == parse_config_text(p.read_text())
