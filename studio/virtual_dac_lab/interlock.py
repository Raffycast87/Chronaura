"""Cross-process exclusion between the real-time Engine and offline Lab jobs.

The Linux Engine and the Python Lab worker both use an exclusive advisory lock
on the same file. The lock is cooperative and therefore must be enabled in all
supported Engine service builds. Failure to acquire it is fail-closed.
"""
from __future__ import annotations

import os
from pathlib import Path

try:  # package import: studio.virtual_dac_lab
    from ..platform_paths import user_data_dir
except ImportError:  # worker subprocess: virtual_dac_lab on studio/ in PYTHONPATH
    from platform_paths import user_data_dir


class InterlockUnavailable(RuntimeError):
    """Raised when another Engine/Lab process owns the shared runtime lock."""


def runtime_lock_path() -> Path:
    configured = os.environ.get("CHRONAURA_ENGINE_LAB_LOCK")
    if configured:
        return Path(configured).expanduser()
    if os.name == "nt" or os.environ.get("CHRONAURA_LAB_DEVELOPMENT_MODE") == "1":
        return user_data_dir() / "runtime" / "engine-lab.lock"
    return Path("/run/chronaura-2.3/engine-lab.lock")


class EngineLabLease:
    """Hold the exclusive Engine/Lab lease for the lifetime of a Lab job."""

    def __init__(self, path: str | os.PathLike[str] | None = None):
        self.path = Path(path) if path is not None else runtime_lock_path()
        self._fd: int | None = None

    def acquire(self) -> "EngineLabLease":
        if self._fd is not None:
            return self
        if os.name == "nt":
            import msvcrt
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o660)
            try:
                if os.fstat(fd).st_size == 0:
                    os.write(fd, b"\0")
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                os.close(fd)
                raise InterlockUnavailable(f"Engine/Lab lock occupato: {self.path}: {exc}") from exc
            self._fd = fd
            return self

        import fcntl
        # Production /run directories are created by systemd with group write
        # permissions. Do not silently create a private lock in another place.
        if os.environ.get("CHRONAURA_LAB_DEVELOPMENT_MODE") == "1":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.parent.is_dir():
            raise InterlockUnavailable(f"directory runtime lock assente: {self.path.parent}")
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_RDWR | getattr(os, "O_CLOEXEC", 0), 0o660)
        except OSError as exc:
            raise InterlockUnavailable(f"impossibile aprire Engine/Lab lock {self.path}: {exc}") from exc
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            os.close(fd)
            raise InterlockUnavailable(f"Engine o altro job offline detiene il lock {self.path}") from exc
        self._fd = fd
        return self

    def release(self) -> None:
        if self._fd is None:
            return
        fd, self._fd = self._fd, None
        try:
            if os.name == "nt":
                import msvcrt
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)

    def __enter__(self) -> "EngineLabLease":
        return self.acquire()

    def __exit__(self, exc_type, exc, tb) -> None:
        self.release()
