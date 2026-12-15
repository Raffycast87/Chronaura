"""Codec demux/probe for S/PDIF IEC60958/IEC61937 bursts (MC-DEC-01).

Control-Plane only: parses the *container* of a bitstream received on a
stereo S16_LE capture (optical/coax), extracts compressed frames
(AC-3 / E-AC-3 / DTS core) and reports the decoded geometry the downstream
non-realtime decode backend must produce. No audio decoding is performed
here and nothing runs in the realtime thread: the actual AC-3/DTS decode
belongs to a separate worker (SCHED_OTHER) feeding PCM to
chronaura_mc_engine; that backend is qualified separately (own ID, CPU and
latency evidence on the target) before any promotion.

Fail-closed: malformed preambles, unknown data types, truncated bursts or
implausible frame sizes yield (None, reason) -- never a guessed geometry.
A burst geometry is only trusted when repeated bursts agree, so a stray
syncword cannot flip the engine configuration; the MC input listener then
applies the switch through the existing Guardian-gated path.
"""
from __future__ import annotations

import struct
from collections import Counter

# IEC 61937 burst preamble (FFmpeg spdifenc.c / IEC60958):
#   Pa, Pb = syncword 0xF872, 0x4E1F ; Pc = burst-info ; Pd = length code.
SYNC1 = 0xF872
SYNC2 = 0x4E1F
BURST_HEADER_WORDS = 4  # Pa Pb Pc Pd (4 x 16 bit = 8 bytes)

# Pc bits 0..6 data_type, bit 7 error flag, bits 8..12 dependent info.
IEC61937_AC3 = 0x01
IEC61937_EAC3 = 0x11
IEC61937_DTS1 = 0x0B
IEC61937_DTS2 = 0x0C
IEC61937_DTS3 = 0x0D
IEC61937_TRUEHD = 0x13  # HDMI only in practice; reported, never decoded here
_CODEC_BY_DATA_TYPE = {
    IEC61937_AC3: "ac3",
    IEC61937_EAC3: "eac3",
    IEC61937_DTS1: "dts",
    IEC61937_DTS2: "dts",
    IEC61937_DTS3: "dts",
    IEC61937_TRUEHD: "truehd",
}

AC3_SYNCWORD = 0x0B77
_AC3_SR = (48000, 44100, 32000)
# ATSC A/52: ff_ac3_frame_size_tab[2*brcode + (fscod==2) ][fscod], words.
_AC3_FRMSIZE = (
    (64, 69, 96), (64, 70, 96), (80, 87, 120), (80, 88, 120),
    (96, 104, 144), (96, 105, 144), (112, 121, 168), (112, 122, 168),
    (128, 139, 192), (128, 140, 192), (160, 174, 240), (160, 175, 240),
    (192, 208, 288), (192, 209, 288), (224, 243, 336), (224, 244, 336),
    (256, 278, 384), (256, 279, 384), (320, 348, 480), (320, 349, 480),
    (384, 417, 576), (384, 418, 576), (448, 487, 672), (448, 488, 672),
    (512, 557, 768), (512, 558, 768), (640, 696, 960), (640, 697, 960),
    (768, 835, 1152), (768, 836, 1152), (896, 975, 1344), (896, 976, 1344),
    (1024, 1114, 1536), (1024, 1115, 1536), (1152, 1253, 1728),
    (1152, 1254, 1728), (1280, 1393, 1920), (1280, 1394, 1920),
)
_AC3_BITRATE_KBPS = (32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224,
                     256, 320, 384, 448, 512, 576, 640)
# acmod: 0=1/0 1=1+1 2=2/0 3=3/0 4=2/1 5=3/1 6=2+2 7=3+2 (+LFE if lfeon)
_AC3_ACMOD_CHANNELS = (1, 2, 2, 3, 3, 4, 4, 5)
_AC3_ACMOD_LAYOUT = ("1.0", "2.0", "2.0", "3.0", "2.1", "3.1", "4.0", "5.0")

DTS_SYNCWORDS = (0x7FFE8001, 0xFFFF1F85, 0x801FFF80, 0x1F85FFFF)
_DTS_SR = (8000, 16000, 32000, 64000, 11025, 22050, 44100, 88200,
           12000, 24000, 48000, 96000, 0, 0, 0, 0)
# DTS NUAs (bits 15..11): number of audio channels minus the LFE when present.
_NUAS_CHANNELS = {0: 1, 1: 2, 2: 3, 3: 4, 4: 5, 5: 6, 6: 7}

# Canonical decoded layouts by channel count (channel names owned by mc_router).
LAYOUT_BY_CHANNELS = {1: "1.0", 2: "2.0", 3: "3.0", 4: "4.0",
                      5: "5.0", 6: "5.1", 7: "6.1", 8: "7.1"}


def parse_burst_header(words):
    """Parse one IEC61937 burst header from 16-bit subframe words.

    Returns (info|None, reason|None). Fail-closed on any inconsistency.
    """
    if len(words) < BURST_HEADER_WORDS:
        return None, "burst header truncated"
    pa, pb, pc, pd = (int(w) & 0xFFFF for w in words[:4])
    if pa != SYNC1 or pb != SYNC2:
        return None, "burst preamble sync not found (not IEC61937 data)"
    if pc & 0x0080:
        return None, "burst error flag set"
    data_type = pc & 0x007F
    codec = _CODEC_BY_DATA_TYPE.get(data_type)
    if codec is None:
        return None, f"unsupported IEC61937 data_type 0x{data_type:02x}"
    # Pd is a bit count for AC-3/E-AC-3 and a byte count for DTS/TrueHD.
    payload_bytes = (pd // 8) if codec in ("ac3", "eac3") else pd
    if payload_bytes <= 0:
        return None, "burst payload length zero/invalid"
    return {
        "codec": codec,
        "data_type": data_type,
        "payload_bytes": int(payload_bytes),
        "dependent_info": (pc >> 8) & 0x1F,
    }, None


def parse_ac3_header(payload: bytes):
    """Parse an AC-3/E-AC-3 syncframe header -> geometry dict or (None, reason)."""
    if len(payload) < 7:
        return None, "ac3 header truncated"
    sync = struct.unpack(">H", payload[:2])[0]
    if sync != AC3_SYNCWORD:
        return None, "ac3 syncword not found"
    # ATSC A/52 syncframe (big-endian): syncword(2) crc1(2)
    # fscod(2)+frmsizecod(6) at byte 4, bsid(5)+bsmod(3) at byte 5,
    # then bsi1: acmod(3)+lfeon(1) at byte 6. Frame size in 16-bit
    # words is ff_ac3_frame_size_tab[frmsizecod][fscod] (38x3, A/52 T5.18).
    fscod = (payload[4] >> 6) & 0x3
    frmsizecod = payload[4] & 0x3F
    if fscod == 3:
        return None, "ac3 fscod==3 riservato (non AC-3 valido)"
    if frmsizecod >= len(_AC3_FRMSIZE):
        return None, "ac3 frmsizecod fuori tabella (0..37)"
    sample_rate = _AC3_SR[fscod]
    frame_bytes = _AC3_FRMSIZE[frmsizecod][fscod] * 2
    if frame_bytes <= 0 or frame_bytes > len(payload) + 2:
        return None, "ac3 declared frame larger than burst payload"
    bsi1 = payload[6]
    acmod = (bsi1 >> 5) & 0x7
    lfe_on = (bsi1 >> 4) & 0x1
    channels = _AC3_ACMOD_CHANNELS[acmod] + lfe_on
    layout = _AC3_ACMOD_LAYOUT[acmod]
    if lfe_on:
        base, sub = layout.split(".")
        layout = f"{base}.{int(sub) + 1}"
    return {
        "codec": "ac3",
        "channels": channels,
        "layout": layout,
        "sample_rate": sample_rate,
        "frame_bytes": frame_bytes,
        "lfe": bool(lfe_on),
    }, None


def parse_dts_header(payload: bytes):
    """Parse a DTS core frame header (syncword, rate, channels, frame size)."""
    if len(payload) < 8:
        return None, "dts header truncated"
    sync = struct.unpack(">I", payload[:4])[0]
    if sync not in DTS_SYNCWORDS:
        return None, "dts syncword not found"
    word1 = struct.unpack(">I", payload[4:8])[0]
    sr_code = (word1 >> 24) & 0xF
    frame_bits = ((word1 >> 4) & 0x7FF) + 1
    nu_channels = (word1 >> 29) & 0x7
    lfe = bool((word1 >> 10) & 0x1)
    # NUAs counts ALL audio channels including the LFE when present
    # (5.1 core = NUAs 5 with LFE flag set); never double-count it.
    channels = _NUAS_CHANNELS.get(nu_channels)
    sample_rate = _DTS_SR[sr_code] if sr_code < len(_DTS_SR) else 0
    if channels is None or not sample_rate:
        return None, "dts geometry fields out of range"
    return {
        "codec": "dts",
        "channels": channels,
        "layout": None,  # resolved by codec_demux/mc_router from count
        "sample_rate": sample_rate,
        "frame_bytes": (frame_bits + 15) // 16 * 2,
        "lfe": lfe,
    }, None


def extract_bursts(words):
    """Scan 16-bit subframe words for IEC61937 bursts.

    Returns (bursts, reason|None). Each burst: codec/data_type/payload
    (bytes) and parsed geometry (or None). Linear resync on (Pa, Pb);
    payload length checked against Pd. Never raises.
    """
    bursts = []
    i = 0
    n = len(words)
    while i + BURST_HEADER_WORDS <= n:
        if (int(words[i]) & 0xFFFF) != SYNC1 or (int(words[i + 1]) & 0xFFFF) != SYNC2:
            i += 1
            continue
        info, _reason = parse_burst_header(words[i:])
        if info is None:
            i += 1
            continue
        n_words = (info["payload_bytes"] + 1) // 2
        end = i + BURST_HEADER_WORDS + n_words
        if end > n:
            return bursts, "burst payload truncated by stream end"
        raw = words[i + BURST_HEADER_WORDS:end]
        payload = struct.pack("<%dH" % len(raw), *[int(w) & 0xFFFF for w in raw])
        geometry = None
        if info["codec"] in ("ac3", "eac3"):
            geometry, _ = parse_ac3_header(payload)
            if geometry is None:
                # S/PDIF transports payload as LE 16-bit subframes while the
                # AC-3 syncframe header is big-endian: retry word-swapped.
                swapped = bytearray(payload)
                for k in range(0, len(swapped) - 1, 2):
                    swapped[k], swapped[k + 1] = swapped[k + 1], swapped[k]
                geometry, _ = parse_ac3_header(bytes(swapped))
        elif info["codec"] == "dts":
            geometry, _ = parse_dts_header(payload)
            if geometry is None:
                swapped = bytearray(payload)
                for k in range(0, len(swapped) - 1, 2):
                    swapped[k], swapped[k + 1] = swapped[k + 1], swapped[k]
                geometry, _ = parse_dts_header(bytes(swapped))
        bursts.append({**info, "payload": payload[:info["payload_bytes"]],
                       "geometry": geometry})
        i = end
    return bursts, None


def probe_geometry(words, confirm_bursts: int = 2):
    """Confirm decoded geometry from repeated bursts (fail-closed).

    Returns geometry dict only when >= confirm_bursts bursts agree; a
    plain PCM stereo stream (no bursts) returns the pcm2 hint instead of
    a guess. TrueHD bursts are reported as unsupported for this path
    (HDMI extraction is a separate, unqualified phase).
    """
    bursts, reason = extract_bursts(words)
    if not bursts:
        if reason:
            return None, reason
        return {"codec": "pcm", "channels": 2, "layout": "2.0",
                "sample_rate": None, "bursts_confirmed": 0}, None
    if all(b["codec"] == "truehd" for b in bursts):
        return None, "TrueHD burst via S/PDIF non supportato in questo percorso (serve estrazione HDMI qualificata)"
    geos = [b["geometry"] for b in bursts if b["geometry"]]
    if not geos:
        codecs = Counter(b["codec"] for b in bursts)
        return None, f"burst presenti ({dict(codecs)}) ma header illeggibile: nessuna geometria dedotta"
    keys = [(g["codec"], g["channels"], g.get("layout"), g["sample_rate"]) for g in geos]
    (codec, channels, layout, rate), count = Counter(keys).most_common(1)[0]
    if count < max(1, int(confirm_bursts)):
        return None, (f"geometria non confermata: {count} burst concordi "
                      f"su {len(geos)} (richiesti {confirm_bursts})")
    if layout is None:
        layout = LAYOUT_BY_CHANNELS.get(channels)
    return {"codec": codec, "channels": channels, "layout": layout,
            "sample_rate": rate, "bursts_confirmed": count}, None
