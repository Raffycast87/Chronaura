"""Cross-platform writable paths for ChronAura Studio development/runtime data."""
from __future__ import annotations
import os
import platform
from pathlib import Path


def user_data_dir(app: str = "ChronAura") -> Path:
    """Return an OS-appropriate per-user data directory without creating it."""
    override = os.environ.get("CHRONAURA_DATA_DIR")
    if override:
        return Path(override).expanduser()
    system = platform.system()
    if system == "Windows":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / app
    if system == "Darwin":
        return Path.home() / "Library" / "Application Support" / app
    base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(base) / app.lower()


def is_windows() -> bool:
    return platform.system() == "Windows"
