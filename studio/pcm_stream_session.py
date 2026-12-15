"""Bounded, persistent PCM worker session for the Sandbox transport.

The worker is a subprocess, never a hardware callback. Input is supplied in
256-frame packets; stdout is drained into a bounded queue so pause/resume keeps
DSP state alive without unbounded buffering.
"""
from __future__ import annotations

import queue
import struct
import subprocess
import threading
import wave
from pathlib import Path


class PcmStreamSession:
    def __init__(self, command: list[str], source: str | Path, *, queue_blocks: int = 16):
        self.command = command
        self.source = Path(source)
        self._queue: queue.Queue[bytes | None] = queue.Queue(maxsize=queue_blocks)
        self._pending = bytearray()
        self._eof = False
        self._error: str | None = None
        self._lock = threading.Lock()
        self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE, bufsize=0)
        self._reader = threading.Thread(target=self._read_output, name="chronaura-pcm-reader", daemon=True)
        self._feeder = threading.Thread(target=self._feed_input, name="chronaura-pcm-feeder", daemon=True)
        self._reader.start()
        self._feeder.start()

    def _feed_input(self) -> None:
        try:
            assert self.process.stdin is not None
            with wave.open(str(self.source), "rb") as wav:
                if wav.getnchannels() != 2 or wav.getsampwidth() not in (2, 3, 4):
                    raise ValueError("Worker PCM: richiesto WAV PCM16/24/32 stereo")
                width = wav.getsampwidth()
                scale = float(1 << (width * 8 - 1))
                while True:
                    chunk = wav.readframes(256)
                    if not chunk:
                        break
                    frames = len(chunk) // (width * 2)
                    values = []
                    for offset in range(0, len(chunk), width):
                        raw = int.from_bytes(chunk[offset:offset + width], "little", signed=True)
                        values.append(raw / scale)
                    packet = struct.pack("<I", frames) + struct.pack("<" + "d" * len(values), *values)
                    self.process.stdin.write(packet)
                    self.process.stdin.flush()
        except (BrokenPipeError, OSError, ValueError, wave.Error) as exc:
            with self._lock:
                self._error = str(exc)
        finally:
            if self.process.stdin:
                try:
                    self.process.stdin.close()
                except OSError:
                    pass

    def _read_output(self) -> None:
        try:
            assert self.process.stdout is not None
            while True:
                block = self.process.stdout.read(32768)
                if not block:
                    break
                self._queue.put(block)
        except (OSError, ValueError) as exc:
            with self._lock:
                self._error = str(exc)
        finally:
            self._queue.put(None)

    def read_frames(self, requested: int) -> bytes:
        """Return up to requested stereo PCM32 frames without waiting for production."""
        if requested <= 0:
            return b""
        wanted = requested * 8
        while len(self._pending) < wanted and not self._eof:
            try:
                item = self._queue.get_nowait()
            except queue.Empty:
                break
            if item is None:
                self._eof = True
            else:
                self._pending.extend(item)
        usable = min(wanted, len(self._pending))
        usable -= usable % 8
        result = bytes(self._pending[:usable])
        del self._pending[:usable]
        return result

    @property
    def error(self) -> str | None:
        with self._lock:
            return self._error

    @property
    def eof(self) -> bool:
        return self._eof and not self._pending

    def close(self) -> None:
        if self.process.poll() is None:
            self.process.terminate()
        try:
            self.process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=2)
