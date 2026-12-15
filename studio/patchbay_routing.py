"""Pure Patchbay PCM routing for the Sandbox data path.

Compiles a chronaura-patchbay graph into a deterministic channel-routing
matrix and applies it to interleaved stereo PCM32 bytes as emitted by the
C++ worker. The module is deliberately pure: no I/O, no threads, no clock,
no hardware. Routing runs strictly AFTER the worker and BEFORE the virtual
sink metrics, so the worker pipe contract and the DSP core stay untouched.

Fail-closed semantics:
- graph without a "routing" key   -> identity map (L->L, R->R, 0 dB);
- explicit "connections": []      -> every destination disconnected (silence);
- destination without connections -> that channel is silent;
- "mute": true                    -> contribution forced to zero gain;
- invalid type, key, range, NaN   -> ValueError at compile time, never later.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from patchbay import RUNTIME_SCHEMA, SCHEMA

_INT32_SCALE = 2147483648.0  # 2^31: same normalization as the PCM32 virtual sink
_INT32_MIN = -2147483648.0
_INT32_MAX = 2147483647.0
_FRAME_BYTES = 8             # stereo int32 LE frame, as produced by the C++ worker
_MAX_CHANNELS = 64
_CONNECTION_KEYS = frozenset({"source_channel", "destination_channel", "gain_db", "mute"})


@dataclass(frozen=True)
class CompiledRouting:
    """Immutable routing matrix; connections are applied in declared order."""

    source_channels: int
    destination_channels: int
    connections: tuple[tuple[int, int, float], ...]  # (source, destination, linear_gain)

    @property
    def is_identity(self) -> bool:
        return (self.source_channels == self.destination_channels
                and self.connections == tuple((c, c, 1.0) for c in range(self.source_channels)))


def db_to_linear(gain_db: float) -> float:
    value = float(gain_db)
    if not math.isfinite(value):
        raise ValueError("gain_db deve essere un numero finito")
    return float(10.0 ** (value / 20.0))


def identity_routing(channels: int = 2) -> CompiledRouting:
    """Explicit identity matrix for reset paths and regression tests."""
    if isinstance(channels, bool) or not isinstance(channels, int) or not 1 <= channels <= _MAX_CHANNELS:
        raise ValueError("numero di canali non valido per il routing identità")
    return CompiledRouting(channels, channels, tuple((c, c, 1.0) for c in range(channels)))


def _node_channels(node: dict, label: str) -> int:
    value = node.get("channels")
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= _MAX_CHANNELS:
        raise ValueError(f"canali {label} non validi nel grafo Patchbay")
    return int(value)


def _channel_index(value: object, channels: int, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{label} deve essere un indice di canale intero")
    if not 0 <= value < channels:
        raise ValueError(f"{label} {value} fuori intervallo 0..{channels - 1}")
    return int(value)


def compile_routing(payload: dict) -> CompiledRouting:
    """Compile a Patchbay graph, or a runtime payload wrapping one, fail-closed.

    Inventory/endpoint checks remain in patchbay.validate_graph; this function
    only guarantees a well-formed, deterministic data-path matrix.
    """
    if not isinstance(payload, dict):
        raise ValueError("grafo Patchbay deve essere un oggetto")
    graph = payload.get("graph") if payload.get("schema") == RUNTIME_SCHEMA else payload
    if not isinstance(graph, dict) or graph.get("schema") != SCHEMA:
        raise ValueError("schema Patchbay non valido per il routing PCM")
    source, destination = graph.get("source"), graph.get("destination")
    if not isinstance(source, dict) or not isinstance(destination, dict):
        raise ValueError("source e destination sono richiesti dal routing Patchbay")
    source_channels = _node_channels(source, "sorgente")
    destination_channels = _node_channels(destination, "destinazione")
    if source_channels != destination_channels:
        raise ValueError("routing Patchbay richiede lo stesso numero di canali per sorgente e destinazione")
    if source_channels != 2:
        raise ValueError("la topologia Patchbay PCM richiede stereo (2 canali)")
    routing = graph.get("routing")
    if routing is None:
        return identity_routing(source_channels)
    if not isinstance(routing, dict) or set(routing) != {"connections"}:
        raise ValueError("routing accetta esclusivamente la chiave 'connections'")
    entries = routing["connections"]
    if not isinstance(entries, list):
        raise ValueError("connections deve essere una lista di collegamenti")
    compiled: list[tuple[int, int, float]] = []
    seen: set[tuple[int, int]] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("ogni collegamento Patchbay deve essere un oggetto")
        if not {"source_channel", "destination_channel"} <= set(entry) or set(entry) - _CONNECTION_KEYS:
            raise ValueError("collegamento Patchbay: chiavi mancanti o non ammesse")
        src = _channel_index(entry["source_channel"], source_channels, "source_channel")
        dst = _channel_index(entry["destination_channel"], destination_channels, "destination_channel")
        if (src, dst) in seen:
            raise ValueError(f"collegamento Patchbay duplicato {src}->{dst}")
        seen.add((src, dst))
        mute = entry.get("mute", False)
        if not isinstance(mute, bool):
            raise ValueError("mute deve essere booleano")
        gain_db = entry.get("gain_db", 0.0)
        if isinstance(gain_db, bool) or not isinstance(gain_db, (int, float)):
            raise ValueError("gain_db deve essere numerico")
        compiled.append((src, dst, 0.0 if mute else db_to_linear(gain_db)))
    return CompiledRouting(source_channels, destination_channels, tuple(compiled))


def apply_routing(data: bytes | bytearray | memoryview, routing: CompiledRouting) -> bytes:
    """Apply the compiled matrix to interleaved stereo PCM32 frames.

    Deterministic pipeline: int32 -> float64 (exact power-of-two scaling),
    fixed-order connection accumulation, round-half-to-even, saturating
    int32 cast. Identity routing returns the input byte for byte.
    """
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise ValueError("payload PCM deve essere bytes, bytearray o memoryview")
    if len(data) % _FRAME_BYTES:
        raise ValueError("PCM32 stereo incompleto: frame non allineato a 8 byte")
    if routing.destination_channels != 2 or routing.source_channels != 2:
        raise ValueError("il worker PCM fornisce solo stereo: routing non compatibile")
    if any(not 0 <= src < 2 or not 0 <= dst < 2 for src, dst, _ in routing.connections):
        raise ValueError("indice canale fuori dal frame stereo del worker PCM")
    if not data:
        return b""
    frames = len(data) // _FRAME_BYTES
    block = np.frombuffer(data, dtype="<i4").reshape(frames, 2).astype(np.float64)
    block /= _INT32_SCALE  # exact power-of-two scaling, no rounding
    out = np.zeros((frames, 2), dtype=np.float64)
    for src, dst, gain in routing.connections:
        out[:, dst] += gain * block[:, src]
    rounded = np.rint(out * _INT32_SCALE)  # exact *2^31, then round-half-to-even
    clipped = np.clip(rounded, _INT32_MIN, _INT32_MAX).astype("<i4")
    return clipped.tobytes()
