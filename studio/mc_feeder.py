"""Multichannel decoded-PCM feeder + ASRC controller (MC-FEED-01).

Non-realtime bridge MC-DEC-02 -> MC engine capture side:

    decode_words() -> interleaved float32 LE PCM
      -> McFeeder: fixed-size blocks + BlockHeader POD
        -> engine capture consumer (feeder thread, SCHED_OTHER)

Invariants (mirror C++ MC-DSP-03): geometry by NAME
(FL FR C LFE SL SR Lrs Rrs); canonical bus FL FR FC LFE BL BR SL SR;
compacted bus-order interleaved input; fail-closed underrun silence,
never invented geometry; ASRC PI slow on ring fill (target 50%),
ratio clamped [0.9,1.1] slew-limited, actuated by the consumer --
never per-sample, never in RT. No ALSA, no I/O, no threads here.
"""
from __future__ import annotations
from dataclasses import dataclass
from codec_decode_worker import DecodeRing, pcm_frame_count

CANONICAL_BUS = ("FL", "FR", "FC", "LFE", "BL", "BR", "SL", "SR")
SLOT_OF = {name: idx for idx, name in enumerate(CANONICAL_BUS)}
# Router names -> canonical slot. C == FC; Cs/Lrs/Rrs -> back slots.
NAME_TO_SLOT = {
    "FL": 0, "FR": 1, "C": 2, "FC": 2, "LFE": 3,
    "BL": 4, "BR": 5, "SL": 6, "SR": 7,
    "Cs": 4, "Lrs": 4, "Rrs": 5,
}
ASRC_RATIO_MIN, ASRC_RATIO_MAX, ASRC_TARGET_FILL = 0.9, 1.1, 0.5


def channel_mask(names) -> int:
    mask = 0
    for name in names:
        slot = NAME_TO_SLOT.get(name)
        if slot is None:
            raise ValueError(f"nome canale sconosciuto: {name!r}")
        mask |= 1 << slot
    return mask


def compact_order(names) -> tuple[int, ...]:
    """Deduplicated slots of `names` in canonical bus order."""
    return tuple(sorted({NAME_TO_SLOT[n] for n in names}))


@dataclass(frozen=True)
class BlockHeader:
    channel_mask: int
    generation_id: int
    sample_rate: int
    frames: int

    @property
    def channel_count(self) -> int:
        return self.channel_mask.bit_count()


@dataclass(frozen=True)
class FeedBlock:
    """Interleaved f32le block; underrun=True means clean silence."""
    header: BlockHeader
    pcm_f32le: bytes
    underrun: bool = False

    @property
    def frames(self) -> int:
        return self.header.frames


class AsrcPiController:
    """Slow PI on ring fill -> resample_ratio (control rate only).

    Producer faster than consumer -> fill rises -> error positive ->
    ratio > 1 (consumer eats faster). Output clamped [0.9,1.1] and
    slew-limited; gains are tiny by design (ultra-light), to be
    measured/qualified on target before any VERIFICATO promotion.
    """

    def __init__(self, *, kp: float = 0.02, ki: float = 0.0005,
                 target: float = ASRC_TARGET_FILL,
                 slew_per_step: float = 0.001):
        if not 0.0 < target < 1.0:
            raise ValueError("target fill deve essere in (0, 1)")
        if kp < 0 or ki < 0 or slew_per_step <= 0:
            raise ValueError("guadagni PI/slew non validi")
        self.kp, self.ki = float(kp), float(ki)
        self.target, self.slew = float(target), float(slew_per_step)
        self._integral = 0.0
        self.ratio = 1.0

    def update(self, fill_fraction: float) -> float:
        err = min(1.0, max(0.0, float(fill_fraction))) - self.target
        # Conditional integration (anti-windup): mirror of C++ AsrcPi —
        # do not integrate further into saturation.
        desired = 1.0 + self.kp * err + self._integral
        push_hi = desired > ASRC_RATIO_MAX and err > 0.0
        push_lo = desired < ASRC_RATIO_MIN and err < 0.0
        if not (push_hi or push_lo):
            self._integral += self.ki * err
        desired = 1.0 + self.kp * err + self._integral
        desired = min(ASRC_RATIO_MAX, max(ASRC_RATIO_MIN, desired))
        step = max(-self.slew, min(self.slew, desired - self.ratio))
        self.ratio += step
        return self.ratio

    def reset(self) -> None:
        self._integral = 0.0
        self.ratio = 1.0


class McFeeder:
    """Fixed-size block assembler over a DecodeRing.

    Producer: push_decoded(pcm, geometry). Consumer: next_block().
    A geometry change bumps generation_id on the first block carrying
    the new mask (consumer forwards it to the DSP geometry apply);
    buffered frames are consumed as-is -- the producer must not push
    mixed geometries without draining, and does so in decode order.
    """

    def __init__(self, *, ring: DecodeRing | None = None,
                 block_frames: int = 1024, asrc: AsrcPiController | None = None):
        if block_frames <= 0:
            raise ValueError("block_frames deve essere positivo")
        self.ring = ring or DecodeRing()
        self.block_frames = int(block_frames)
        self.asrc = asrc or AsrcPiController()
        self._mask, self._rate, self._generation = 0, 0, 0
        self.underrun_blocks = 0
        self.geometry_changes = 0

    def push_decoded(self, pcm: bytes, geometry: dict) -> bool:
        """Queue decoded PCM; False on ring overflow (newest dropped).

        Geometry is adopted only when the chunk fits the ring.
        """
        names, rate = geometry.get("channel_names"), geometry.get("sample_rate")
        if not names or not isinstance(rate, int) or isinstance(rate, bool) or rate <= 0:
            raise ValueError("geometria incompleta: channel_names/sample_rate richiesti")
        mask = channel_mask(names)
        frames = pcm_frame_count(pcm, len(names))
        if frames <= 0 or len(pcm) != frames * len(names) * 4:
            raise ValueError("payload PCM non allineato a frame f32 interleaved")
        if not self.ring.write(pcm):
            return False
        if mask != self._mask or rate != self._rate:
            self._mask, self._rate = mask, rate
            self._generation += 1
            self.geometry_changes += 1
        return True

    def fill_fraction(self) -> float:
        return self.ring.available() / max(1, self.ring._cap)

    def asrc_update(self) -> float:
        return self.asrc.update(self.fill_fraction())

    def _block_bytes(self) -> int:
        return self.block_frames * self._mask.bit_count() * 4

    def _header(self) -> BlockHeader:
        return BlockHeader(self._mask, self._generation,
                           self._rate, self.block_frames)

    def next_block(self) -> FeedBlock | None:
        """Next block; None only before any geometry was pushed."""
        if self._mask == 0:
            return None
        need = self._block_bytes()
        if self.ring.available() >= need:
            data = self.ring.read(need)
            if len(data) == need:
                return FeedBlock(self._header(), data)
        self.underrun_blocks += 1
        return FeedBlock(self._header(), bytes(need), underrun=True)

    def silence_block(self) -> FeedBlock | None:
        """Explicit discontinuity silence (e.g. upstream XRUN)."""
        if self._mask == 0:
            return None
        self.underrun_blocks += 1
        return FeedBlock(self._header(), bytes(self._block_bytes()),
                         underrun=True)


__all__ = [
    "CANONICAL_BUS", "NAME_TO_SLOT", "ASRC_RATIO_MIN", "ASRC_RATIO_MAX",
    "ASRC_TARGET_FILL", "channel_mask", "compact_order", "BlockHeader",
    "FeedBlock", "AsrcPiController", "McFeeder",
]
