"""Strict JSON decoding for untrusted ChronAura metadata.

Rejects duplicate object keys, non-standard numeric constants, oversized input,
excessive nesting and non-finite numbers. This module is intentionally small
and dependency-free so Studio and offline Lab share the same parser policy.
"""
from __future__ import annotations
import json
import math
from pathlib import Path
import os
import stat
from typing import Any

DEFAULT_MAX_BYTES = 1_048_576
MAX_DEPTH = 32
MAX_CONTAINER_ITEMS = 100_000
MAX_STRING_CHARS = 262_144


class StrictJSONError(ValueError):
    pass


def _pairs_no_duplicates(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise StrictJSONError(f"chiave JSON duplicata: {key}")
        result[key] = value
    return result


def _reject_constant(value: str):
    raise StrictJSONError(f"costante JSON non ammessa: {value}")


def _finite_float(value: str) -> float:
    parsed = float(value)
    if not math.isfinite(parsed):
        raise StrictJSONError("numero JSON non finito")
    return parsed


def _bounded_int(value: str) -> int:
    parsed = int(value, 10)
    if parsed.bit_length() > 256:
        raise StrictJSONError("intero JSON oltre il limite")
    return parsed


def _validate_tree(value: Any, depth: int = 0) -> None:
    if depth > MAX_DEPTH:
        raise StrictJSONError("annidamento JSON oltre il limite")
    if isinstance(value, str):
        if len(value) > MAX_STRING_CHARS:
            raise StrictJSONError("stringa JSON oltre il limite")
    elif isinstance(value, float):
        if not math.isfinite(value):
            raise StrictJSONError("numero JSON non finito")
    elif isinstance(value, list):
        if len(value) > MAX_CONTAINER_ITEMS:
            raise StrictJSONError("array JSON oltre il limite")
        for item in value:
            _validate_tree(item, depth + 1)
    elif isinstance(value, dict):
        if len(value) > MAX_CONTAINER_ITEMS:
            raise StrictJSONError("oggetto JSON oltre il limite")
        for key, item in value.items():
            if not isinstance(key, str):
                raise StrictJSONError("chiave JSON non testuale")
            _validate_tree(key, depth + 1)
            _validate_tree(item, depth + 1)


def loads_strict(data: str | bytes, *, max_bytes: int = DEFAULT_MAX_BYTES) -> Any:
    if isinstance(data, bytes):
        if len(data) > max_bytes:
            raise StrictJSONError("documento JSON oltre il limite")
        try:
            source = data.decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            raise StrictJSONError("JSON non codificato in UTF-8 valido") from exc
    elif isinstance(data, str):
        if len(data.encode("utf-8")) > max_bytes:
            raise StrictJSONError("documento JSON oltre il limite")
        source = data
    else:
        raise TypeError("loads_strict accetta soltanto str o bytes")
    try:
        result = json.loads(source, object_pairs_hook=_pairs_no_duplicates,
                            parse_constant=_reject_constant, parse_float=_finite_float,
                            parse_int=_bounded_int)
    except StrictJSONError:
        raise
    except (json.JSONDecodeError, UnicodeError, ValueError) as exc:
        raise StrictJSONError(f"JSON non valido: {exc}") from exc
    _validate_tree(result)
    return result


def read_json_file(path: str | Path, *, max_bytes: int = DEFAULT_MAX_BYTES) -> Any:
    """Read one regular, non-symlink file with a bounded no-follow open."""
    p = Path(path)
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(p, flags)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise StrictJSONError("il file JSON non è un file regolare")
        if info.st_size < 0 or info.st_size > max_bytes:
            raise StrictJSONError("file JSON oltre il limite")
        chunks = []
        remaining = max_bytes + 1
        while remaining:
            block = os.read(fd, min(65_536, remaining))
            if not block:
                break
            chunks.append(block)
            remaining -= len(block)
        raw = b"".join(chunks)
        if len(raw) > max_bytes or len(raw) != info.st_size:
            raise StrictJSONError("dimensione file JSON cambiata durante la lettura")
        after = os.fstat(fd)
        if (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns) != \
           (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns):
            raise StrictJSONError("file JSON modificato durante la lettura")
        return loads_strict(raw, max_bytes=max_bytes)
    finally:
        os.close(fd)
