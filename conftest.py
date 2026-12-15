"""Pytest isolation: keep Studio Lab state out of /var/lib and production paths."""
from __future__ import annotations
import os
import tempfile
from pathlib import Path

# studio.server imports LabService at module import time. Tests must never create
# files under the production /var/lib/chronaura-lab tree.
_TEST_LAB_ROOT = Path(tempfile.mkdtemp(prefix="chronaura-pytest-lab-"))
os.environ["CHRONAURA_LAB_WORKSPACE"] = str(_TEST_LAB_ROOT)
os.environ.setdefault("CHRONAURA_LAB_DEVELOPMENT_MODE", "1")
