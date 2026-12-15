"""Non-realtime decode worker for IEC61937 bitstreams (MC-DEC-02).

Pipeline position (Control Plane only, never the realtime thread):

    SB1240 optical capture (stereo S16_LE subframes)
      -> codec_demux: IEC61937 burst reassembly + probe_geometry()
      -> THIS worker: burst payloads -> PCM frames (interleaved)
      -> bounded ring buffer -> chronaura_mc_engine capture side
      -> mc_router.matrix_mc_block() 5.1->2.2 etc. -> McDsp -> playback

The SB1240 is intentionally *not* presented as a multichannel device:
its ALSA capture is a 2-channel S/PDIF container. The multichannel
geometry exists only inside the burst payloads; this worker is what
turns a confirmed compressed essence into PCM the MC engine consumes.

Backend discipline (fail-closed, ultra-light):
- Decode is delegated to an external backend (default: ``ffmpeg`` on
  PATH) as a SCHED_OTHER subprocess; no decoder code runs in the
  realtime path and this module never opens an ALSA capture PCM.
- No backend -> (None, geometry, reason): callers surface ``blocked``,
  never invented PCM from the 2ch container.
- Tests inject a synthetic decoder callable (no ffmpeg/hardware).
- TrueHD over S/PDIF refused; eARC/HDMI extraction is a separate phase.

Latency budget (ex-ante, qualify on VM42): AC-3 frame 32 ms @48 kHz,
ring ~50-100 ms end-to-end (quasi-RT). CPU: non-RT core, <=~5% proposed,
measured on target before any VERIFICATO promotion (MC-DEC-02).
"""
from __future__ import annotations

import shutil
import struct
import subprocess
import threading

import codec_demux as dec

CODEC_TO_FFMPEG = {"ac3": "ac3", "eac3": "eac3", "dts": "dts",
                   "truehd": "truehd", "dtshd": "dtshd"}
_PCM_FORMAT = "f32le"

# --- TST-110 Phase A: bed-only decode of already-demuxed essence ----------
# TrueHD / DTS-HD MA arrive DEMUXED (HDMI/file extraction is a separate,
# unqualified phase); this path never sees an S/PDIF container carrying them.
BED_CODECS = ("truehd", "dtshd")
BED_MAX_CHANNELS = 8                      # bed 7.1 ceiling, fail-closed above
BED_RATES = (44100, 48000, 88200, 96000, 176400, 192000)
BED_TRANSPORTS = ("hdmi_file", "spdif")


class DecodeRing:
    """Bounded ring for decoded PCM blocks (worker -> engine feeder).

    Fixed capacity at construction (default ~100 ms @48 kHz 5.1 f32);
    overflow drops the *newest* block with a counter, never blocks.
    """

    def __init__(self, capacity_bytes: int = 48 * 100 * 6 * 4):
        self._buf = bytearray(capacity_bytes)
        self._cap = capacity_bytes
        self._head = 0
        self._tail = 0
        self._size = 0
        self._lock = threading.Lock()
        self.dropped_blocks = 0

    def write(self, data: bytes) -> bool:
        with self._lock:
            if len(data) > self._cap - self._size:
                self.dropped_blocks += 1
                return False
            n = len(data)
            start = self._head
            first = min(n, self._cap - start)
            self._buf[start:start + first] = data[:first]
            if first < n:
                self._buf[0:n - first] = data[first:]
            self._head = (start + n) % self._cap
            self._size += n
            return True

    def read(self, n: int) -> bytes:
        with self._lock:
            n = min(n, self._size)
            if n <= 0:
                return b""
            out = bytearray(n)
            start = self._tail
            first = min(n, self._cap - start)
            out[:first] = self._buf[start:start + first]
            if first < n:
                out[first:] = self._buf[0:n - first]
            self._tail = (start + n) % self._cap
            self._size -= n
            return bytes(out)

    def available(self) -> int:
        with self._lock:
            return self._size


def _ffmpeg_decode(payloads, geometry, *, ffmpeg_path):
    """Decode concatenated codec frames via ffmpeg pipe -> float32 LE PCM."""
    codec = CODEC_TO_FFMPEG.get(geometry["codec"])
    if codec is None:
        return None, f"codec {geometry['codec']!r} non decodificabile da questo worker"
    cmd = [ffmpeg_path, "-hide_banner", "-loglevel", "error",
           "-f", codec, "-i", "pipe:0",
           "-f", _PCM_FORMAT, "-ac", str(geometry["channels"]),
           "-ar", str(geometry["sample_rate"]), "pipe:1"]
    try:
        proc = subprocess.run(cmd, input=b"".join(payloads),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, f"backend di decodifica non disponibile: {exc}"
    if proc.returncode != 0 or not proc.stdout:
        err = (proc.stderr or b"")[:200].decode("utf-8", "replace").strip()
        return None, f"decodifica fallita (rc={proc.returncode}): {err or 'output vuoto'}"
    return proc.stdout, None


def decode_words(words, *, confirm_bursts=2, decoder=None, ffmpeg_path=None):
    """Probe + decode one word buffer -> (pcm|None, geometry|None, reason|None).

    PCM essence -> (None, pcm_geometry, None): historical container path.
    Compressed + no backend -> (None, geometry, reason): fail-closed blocked.
    Compressed + backend -> (pcm_bytes, geometry, None), interleaved f32le
    at the essence rate/channels. Inconclusive -> (None, None, reason).
    ``decoder`` overrides ffmpeg (tests / future libavcodec glue).
    """
    geometry, reason = dec.probe_geometry(words, confirm_bursts=confirm_bursts)
    if geometry is None:
        return None, None, reason
    if geometry["codec"] == "pcm":
        return None, geometry, None
    bursts, _ = dec.extract_bursts(words)
    payloads = [b["payload"] for b in bursts if b["geometry"]]
    if not payloads:
        return None, geometry, "burst confermati ma nessun payload decodificabile"
    if decoder is not None:
        pcm, dec_reason = decoder(payloads, geometry)
        if pcm is None:
            return None, geometry, dec_reason or "decodifica fallita"
        return pcm, geometry, None
    path = ffmpeg_path or shutil.which("ffmpeg")
    if path and not shutil.which(path):
        return None, geometry, (
            "backend di decodifica non disponibile (ffmpeg assente) -- "
            "essenza compressa non decodificata, nessuna geometria PCM inventata")
    if not path:
        return None, geometry, (
            "nessun backend di decodifica disponibile (ffmpeg assente) -- "
            "essenza compressa non decodificata, nessuna geometria PCM inventata")
    pcm, dec_reason = _ffmpeg_decode(payloads, geometry, ffmpeg_path=path)
    if pcm is None:
        return None, geometry, dec_reason
    return pcm, geometry, None


def decode_bed_essence(payloads, geometry, *, transport="hdmi_file",
                       decoder=None, ffmpeg_path=None):
    """TST-110 Phase A: bed-only decode of already-demuxed essence.

    TrueHD / DTS-HD MA essence (from an HDMI/file demuxer upstream, never
    from an S/PDIF container) decoded via the injectable backend (synthetic
    in tests, ffmpeg default). The result is the discrete bed ONLY (<=7.1):
    object metadata (Atmos JOC / DTS:X extensions) is dropped by the
    backend and declared absent -- never presented as a full object decode
    (Phase B needs a proprietary licence, out of scope here).

    Returns (kind, pcm|None, geometry|None, reason|None):
      kind == "bed_only"  -> pcm f32le interleaved, geometry annotated with
                             objects="absent" + bed_only=True
      kind == "blocked"   -> fail-closed (None pcm), reason readable
    S/PDIF transport for bed codecs is refused before any decoder runs.
    """
    codec = (geometry or {}).get("codec")
    if codec not in BED_CODECS:
        return "blocked", None, geometry, f"codec {codec!r} non-bed (atteso {BED_CODECS})"
    if transport not in BED_TRANSPORTS:
        return "blocked", None, geometry, f"transport {transport!r} non dichiarato"
    if transport == "spdif":
        return "blocked", None, geometry, (
            "TrueHD/DTS-HD su contenitore S/PDIF rifiutato: serve estrazione "
            "HDMI/file demuxata a monte (TST-110 Fase A), nessuna geometria inventata")
    channels = int(geometry.get("channels") or 0)
    rate = geometry.get("sample_rate")
    if not (1 <= channels <= BED_MAX_CHANNELS):
        return "blocked", None, geometry, f"canali bed fuori range (1..{BED_MAX_CHANNELS}): {channels}"
    if rate not in BED_RATES:
        return "blocked", None, geometry, f"sample_rate bed non ammesso: {rate!r}"
    payloads = list(payloads or [])
    if not payloads:
        return "blocked", None, geometry, "essenza bed vuota: nessun payload demuxato"
    if decoder is not None:
        pcm, dec_reason = decoder(payloads, {**geometry, "transport": "hdmi_file"})
        if pcm is None:
            return "blocked", None, geometry, dec_reason or "decodifica bed fallita"
    else:
        path = ffmpeg_path or shutil.which("ffmpeg")
        if not path or not shutil.which(path):
            return "blocked", None, geometry, (
                "nessun backend di decodifica bed disponibile (ffmpeg assente) -- "
                "bed non decodificato, nessuna geometria PCM inventata")
        pcm, dec_reason = _ffmpeg_decode(payloads, geometry, ffmpeg_path=path)
        if pcm is None:
            return "blocked", None, geometry, dec_reason
    frames = pcm_frame_count(pcm, channels)
    if frames <= 0:
        return "blocked", None, geometry, "backend bed: output PCM vuoto o non interleaveabile"
    geo = {**geometry,
           "transport": "hdmi_file",
           "bed_only": True,
           "objects": "absent",
           "layout": geometry.get("layout") or dec.LAYOUT_BY_CHANNELS.get(channels)}
    return "bed_only", pcm, geo, f"bed {channels}ch @{rate} Hz decodificato; oggetti assenti (solo bed)"


def pcm_frame_count(pcm: bytes, channels: int) -> int:
    if channels <= 0:
        return 0
    return (len(pcm) // 4) // channels


def pcm_words_f32(pcm: bytes):
    return struct.unpack("<%df" % (len(pcm) // 4), pcm)

