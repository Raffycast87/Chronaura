"""Deterministic PCM32 file consumer for the isolated Sandbox virtual sink.

This is deliberately not a hardware backend or a realtime audio callback. It
validates and reads the post-DSP C++ renderer's PCM32 WAV in bounded blocks;
the transport clock determines the requested frame budget, while position and
metrics advance only for frames actually read.
"""
from __future__ import annotations

import hashlib
import math
import struct
import wave
from pathlib import Path


class PcmVirtualSinkError(RuntimeError):
    pass


def consume_pcm32(path: str | Path, offset_frames: int, requested_frames: int,
                  expected_rate: int, block_frames: int = 4096) -> dict:
    if offset_frames < 0 or requested_frames < 0 or expected_rate <= 0:
        raise PcmVirtualSinkError("parametri PCM virtual sink non validi")
    source = Path(path)
    if not source.is_file():
        raise PcmVirtualSinkError("artefatto PCM renderizzato non disponibile")
    consumed = blocks = samples = 0
    sum_squares = 0.0
    peak = 0.0
    digest = hashlib.sha256()
    try:
        with wave.open(str(source), "rb") as pcm:
            if (pcm.getnchannels() != 2 or pcm.getsampwidth() != 4
                    or pcm.getcomptype() != "NONE" or pcm.getframerate() != expected_rate):
                raise PcmVirtualSinkError("formato PCM virtual sink non compatibile (atteso stereo PCM32 non compresso)")
            total = pcm.getnframes()
            if offset_frames > total:
                raise PcmVirtualSinkError("offset PCM oltre la durata dell'artefatto")
            pcm.setpos(offset_frames)
            remaining = min(requested_frames, total - offset_frames)
            while remaining:
                count = min(block_frames, remaining)
                data = pcm.readframes(count)
                actual = len(data) // 8
                if actual != count:
                    raise PcmVirtualSinkError("lettura PCM incompleta dal renderer C++")
                digest.update(data)
                for left, right in struct.iter_unpack("<ii", data):
                    for sample in (left, right):
                        normalized = sample / 2147483648.0
                        if not math.isfinite(normalized):
                            raise PcmVirtualSinkError("campione PCM non finito")
                        peak = max(peak, abs(normalized))
                        sum_squares += normalized * normalized
                        samples += 1
                consumed += actual
                blocks += 1
                remaining -= actual
            return {"frames_consumed": consumed, "blocks_consumed": blocks,
                    "total_frames": total, "eof": offset_frames + consumed >= total,
                    "format": "stereo-pcm32", "sample_rate_hz": expected_rate,
                    "peak_fs": peak, "rms_fs": math.sqrt(sum_squares / samples) if samples else 0.0,
                    "sample_count": samples, "sum_squares": sum_squares,
                    "sha256": digest.hexdigest()}
    except (wave.Error, OSError) as exc:
        raise PcmVirtualSinkError(f"artefatto PCM non leggibile: {exc}") from exc
