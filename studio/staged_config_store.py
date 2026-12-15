"""Crash-resilient JSON persistence for Studio's staged configuration.

This module deliberately does not know audio semantics; callers validate the
configuration before handing it to the store.
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path


def atomic_json_write(path: Path, payload: dict) -> None:
    """Write JSON without exposing a partially-written destination file.

    Temporary files are created beside the destination to ensure os.replace is
    performed on the same filesystem. The temporary file is flushed and fsynced
    before replacement; the parent directory is fsynced where supported.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_path, path)
        # Directory fsync makes the rename durable on POSIX; tolerate platforms
        # where opening/fsyncing directories is not supported.
        try:
            dir_fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        except (OSError, AttributeError):
            pass
    finally:
        try:
            temp_path.unlink(missing_ok=True)
        except OSError:
            pass
