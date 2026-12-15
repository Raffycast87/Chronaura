from __future__ import annotations

import struct
import sys
import time
import wave
from pathlib import Path

from pcm_stream_session import PcmStreamSession


def _source(path: Path, frames: int = 1024) -> None:
    payload = b"".join(struct.pack("<hh", i % 16000, -(i % 16000)) for i in range(frames))
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(48000)
        wav.writeframes(payload)


def _fake_worker(path: Path) -> None:
    path.write_text(r'''#!/usr/bin/env python3
import struct, sys
src = sys.stdin.buffer
out = sys.stdout.buffer
while True:
    h = src.read(4)
    if not h: break
    if len(h) != 4: raise SystemExit(3)
    n = struct.unpack("<I", h)[0]
    raw = src.read(n * 16)
    if len(raw) != n * 16: raise SystemExit(4)
    values = struct.unpack("<" + "d" * (n * 2), raw)
    out.write(b"".join(struct.pack("<i", max(-2147483648, min(2147483647, int(x * 2147483647)))) for x in values))
    out.flush()
''', encoding="utf-8")
    path.chmod(0o755)


def _read_eventually(session: PcmStreamSession, frames: int) -> bytes:
    deadline = time.monotonic() + 3
    chunks = bytearray()
    while len(chunks) < frames * 8 and time.monotonic() < deadline:
        chunks.extend(session.read_frames(frames - len(chunks) // 8))
        if len(chunks) < frames * 8:
            time.sleep(0.005)
    assert len(chunks) == frames * 8
    return bytes(chunks)


def test_persistent_session_preserves_order_across_separate_reads(tmp_path):
    source, worker = tmp_path / "source.wav", tmp_path / "worker.py"
    _source(source)
    _fake_worker(worker)
    session = PcmStreamSession([sys.executable, str(worker)], source, queue_blocks=2)
    try:
        first = _read_eventually(session, 256)
        # No input is sent by the consumer while paused; worker state remains alive.
        time.sleep(0.03)
        second = _read_eventually(session, 768)
        assert len(first + second) == 1024 * 8
        left0, right0 = struct.unpack_from("<ii", first)
        left1, right1 = struct.unpack_from("<ii", second)
        assert left0 == 0 and right0 == 0
        assert left1 > 0 and right1 == -left1
        assert session.process.wait(timeout=3) == 0
    finally:
        session.close()
