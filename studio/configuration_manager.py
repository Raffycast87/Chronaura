"""Configuration file parsing boundary for ChronAura Studio.

Pure parsing rules are kept separate from HTTP and runtime control.
"""
from pathlib import Path


def parse_config_text(raw: str | None) -> dict:
    if raw is None:
        return {}
    values = {}
    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.split("#", 1)[0].strip()
    return values


def parse_config_file(path: Path) -> dict:
    try:
        raw = path.read_text(errors="replace")
    except (OSError, PermissionError):
        return {}
    return parse_config_text(raw)
