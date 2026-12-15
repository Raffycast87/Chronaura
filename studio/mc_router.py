"""Professional MC router matrix builder (MC-ROUTE-01).

Builds explicit high/low routing matrices for ca::mc::McDsp
(output = matrix_high*high_band + matrix_low*low_band) from a decoded
source layout to the operator-forced output layout.

Rules (fail-closed, professional AV-receiver semantics):
- The operator forces the output layout ("2.2", "5.2", "7.1"...).
- Identity is by channel NAME (FL FR C LFE SL SR Cs Lrs Rrs).
- Bass management: LR4 split; low bands of mains summed and distributed
  over ALL output subs with energy-normalised weights (1/sqrt(n)),
  plus the discrete LFE itself.
- Downmix folds use standard -3 dB Lo/Ro and are declared in notes.
- Upmix only when explicitly requested; never silent synthesis.
"""
from __future__ import annotations

import math

_BASE_NAMES = {
    1: ("C",),
    2: ("FL", "FR"),
    3: ("FL", "FR", "C"),
    4: ("FL", "FR", "SL", "SR"),
    5: ("FL", "FR", "C", "SL", "SR"),
    6: ("FL", "FR", "C", "SL", "SR", "Cs"),
    7: ("FL", "FR", "C", "SL", "SR", "Lrs", "Rrs"),
}
MAX_COEFF = 4.0
CROSSOVER_MIN_HZ = 10.0


DOWNMIX_STEREO_NORM = 0.55  # declared Lo/Ro norm (mirror UniversalDsp)


def layout_names(layout, *, allow_stereo_source=False,
                 allow_stereo_destination=False):
    """Ordered speaker names for a layout label, or None if unsupported.

    Decoded stereo/mono sources ("2.0"/"1.0", e.g. a 2.0 AC-3 service) are
    valid SOURCE layouts with allow_stereo_source=True; they remain invalid
    as operator-forced MC destinations (those belong to the stereo engine).
    """
    if not isinstance(layout, str) or "." not in layout:
        return None
    base_s, sub_s = layout.split(".", 1)
    try:
        base, subs = int(base_s), int(sub_s)
    except ValueError:
        return None
    if str(base) != base_s or str(subs) != sub_s or base not in _BASE_NAMES:
        return None
    if subs < 0 or subs > 2 or base + subs > 8:
        return None
    if base + subs < 3 and not allow_stereo_source \
            and not allow_stereo_destination:
        return None
    if base + subs < 1:
        return None
    names = list(_BASE_NAMES[base])
    if subs == 1:
        names.append("LFE")
    elif subs == 2:
        names.extend(("LFE1", "LFE2"))
    return names


def _sub_names(names):
    return [n for n in names if n.startswith("LFE")]


def _is_sub(name):
    return name in ("LFE", "LFE1", "LFE2")


def _build_core(source_layout, target_layout, *, crossover_hz=None,
                upmix=False):
    """Core matrices + context; build_routing() is the public contract."""
    src = layout_names(source_layout, allow_stereo_source=True)
    dst = layout_names(target_layout, allow_stereo_destination=True)
    if src is None:
        return None, None, [f"sorgente non supportata: {source_layout!r}"]
    if dst is None:
        return None, None, [f"destinazione non supportata: {target_layout!r}"]
    if crossover_hz is not None:
        if (not isinstance(crossover_hz, (int, float)) or isinstance(crossover_hz, bool)
                or not math.isfinite(float(crossover_hz))
                or not (CROSSOVER_MIN_HZ <= float(crossover_hz) < 200000.0)):
            return None, None, [f"crossover_hz fuori range valido: {crossover_hz!r}"]
        crossover_hz = float(crossover_hz)
    n_in, n_out = len(src), len(dst)
    hi = [[0.0] * n_in for _ in range(n_out)]
    lo = [[0.0] * n_in for _ in range(n_out)]
    notes = []
    dst_pos = {name: i for i, name in enumerate(dst)}
    src_pos = {name: i for i, name in enumerate(src)}
    dst_subs = [dst_pos[n] for n in _sub_names(dst)]
    src_subs = [src_pos[n] for n in _sub_names(src)]
    bass_managed = crossover_hz is not None

    def sub_weight(k):
        return 1.0 if k <= 1 else 1.0 / math.sqrt(k)

    for name in dst:  # mains present in both: direct 1:1 by name
        if not _is_sub(name) and name in src_pos:
            hi[dst_pos[name]][src_pos[name]] = 1.0

    for i in src_subs:  # discrete LFE(s) -> target sub(s), normalised
        w = sub_weight(len(dst_subs)) if len(src_subs) == 1 else 1.0 / max(len(dst_subs), 1)
        for o in dst_subs:
            if bass_managed:
                lo[o][i] += w
            else:
                hi[o][i] += w
    if src_subs and dst_subs:
        notes.append(f"LFE discreto sorgente distribuito su {len(dst_subs)} sub destinazione")

    if bass_managed and dst_subs:  # low bands of mains -> subs
        w = sub_weight(len(dst_subs))
        for name in src:
            if not _is_sub(name) and name in dst_pos:
                i = src_pos[name]
                for o in dst_subs:
                    lo[o][i] += w
        notes.append(f"bass management @{crossover_hz:g} Hz: bande basse -> {len(dst_subs)} sub (peso {w:.4f})")
    return hi, lo, notes, src, dst, dst_subs, src_subs, bass_managed



def build_routing(source_layout, target_layout, *, crossover_hz=None,
                  upmix=False):
    """(matrix_high, matrix_low, notes) source->target, fail-closed."""
    res = _build_core(source_layout, target_layout,
                      crossover_hz=crossover_hz, upmix=upmix)
    if res[0] is None:
        return None, None, res[2]
    hi, lo, notes, src, dst, dst_subs, src_subs, bass_managed = res
    dst_pos = {name: i for i, name in enumerate(dst)}
    src_pos = {name: i for i, name in enumerate(src)}
    side = 1.0 / math.sqrt(2.0)  # -3 dB Lo/Ro
    dropped = [n for n in src if n not in dst_pos and not _is_sub(n)]
    if "C" in dropped and "FL" in dst_pos and "FR" in dst_pos:
        hi[dst_pos["FL"]][src_pos["C"]] += side
        hi[dst_pos["FR"]][src_pos["C"]] += side
        notes.append("C ripiegato in FL/FR (-3 dB)")
    if "SL" in dropped and "FL" in dst_pos:
        hi[dst_pos["FL"]][src_pos["SL"]] += side
        notes.append("SL ripiegato in FL (-3 dB)")
    if "SR" in dropped and "FR" in dst_pos:
        hi[dst_pos["FR"]][src_pos["SR"]] += side
        notes.append("SR ripiegato in FR (-3 dB)")
    rear = [n for n in dropped if n in ("Cs", "Lrs", "Rrs")]
    if rear and dst == ["FL", "FR"]:
        # Stereo destination: Lrs->FL, Rrs->FR, Cs->both (declared Lo/Ro).
        if "Lrs" in rear:
            hi[dst_pos["FL"]][src_pos["Lrs"]] += side
        if "Rrs" in rear:
            hi[dst_pos["FR"]][src_pos["Rrs"]] += side
        if "Cs" in rear:
            hi[dst_pos["FL"]][src_pos["Cs"]] += side
            hi[dst_pos["FR"]][src_pos["Cs"]] += side
        notes.append(f"posteriori {rear} ripiegati in FL/FR (-3 dB, downmix stereo)")
    elif rear and "SL" in dst_pos and "SR" in dst_pos:
        for n in rear:
            hi[dst_pos["SL"]][src_pos[n]] += side
            hi[dst_pos["SR"]][src_pos[n]] += side
        notes.append(f"posteriori {rear} ripiegati in SL/SR (-3 dB)")
    unhandled = [n for n in dropped if n not in ("C", "SL", "SR", "Cs", "Lrs", "Rrs")]
    if unhandled:
        return None, None, [f"canali sorgente senza destinazione dichiarata: {unhandled}"]

    missing = [n for n in dst if n not in src_pos and not _is_sub(n)]
    if missing:
        if not upmix:
            return None, None, [f"destinazioni assenti nella sorgente senza upmix esplicito: {missing}"]
        if "FL" not in src_pos or "FR" not in src_pos:
            return None, None, [f"upmix richiede FL/FR nella sorgente: {missing}"]
        for name in missing:
            o = dst_pos[name]
            hi[o][src_pos["FL"]] += 0.5
            hi[o][src_pos["FR"]] += 0.5
            notes.append(f"upmix esplicito: {name} = 0.5*(FL+FR)")

    if not dst_subs and src_subs and dst == ["FL", "FR"]:
        # Stereo downmix destination ("2.0"): discrete LFE folds at 1.0 into
        # FL/FR (declared, mirror UniversalDsp kStereo20). Other sub-less
        # destinations keep the historical declared exclusion below.
        for i in src_subs:
            hi[dst_pos["FL"]][i] += 1.0
            hi[dst_pos["FR"]][i] += 1.0
        notes.append("LFE sorgente ripiegato in FL/FR (1.0, downmix stereo dichiarato)")
    elif not dst_subs and src_subs:
        notes.append("avviso: sorgente con LFE ma destinazione senza sub: LFE escluso")
    if bass_managed and not dst_subs:
        if dst == ["FL", "FR"]:
            return None, None, ["bass management non ammesso verso destinazione stereo 2.0 senza sub (usare downmix full-band)"]
        return None, None, ["bass management richiesto ma la destinazione non ha sub"]
    for row in hi + lo:
        for v in row:
            if not math.isfinite(v) or abs(v) > MAX_COEFF:
                return None, None, [f"coefficiente matrice fuori range: {v!r}"]
    if not notes:
        notes.append("routing diretto 1:1 per nome canale")
    return hi, lo, notes


def matrix_mc_block(source_layout, target_layout, *, crossover_hz=None,
                    upmix=False, sample_rate=None, lfe_gain_db=None,
                    channel_gain_db=None, channel_delay_samples=None):
    """mc block dict for topology='matrix' (channels=decoded source count,
    output_channels=forced operator layout). Returns (block|None, reason, notes)."""
    src = layout_names(source_layout, allow_stereo_source=True)
    dst = layout_names(target_layout, allow_stereo_destination=True)
    if src is None or dst is None:
        return None, "layout sorgente/destinazione non supportato", []
    hi, lo, notes = build_routing(source_layout, target_layout,
                                  crossover_hz=crossover_hz, upmix=upmix)
    if hi is None:
        return None, "; ".join(notes), notes
    if target_layout == "2.0":
        # Declared stereo-downmix norm folded into the explicit coefficients
        # (mirror UniversalDsp kStereo20 norm_gain=0.55): the engine matrix
        # has no separate norm term, so Python<->C++ stay the same contract.
        hi = [[v * DOWNMIX_STEREO_NORM for v in row] for row in hi]
        lo = [[v * DOWNMIX_STEREO_NORM for v in row] for row in lo]
        notes.append("downmix stereo 2.0: coefficienti normalizzati x0.55 (dichiarato)")
    return {
        "channels": len(src),
        "output_channels": len(dst),
        "layout": target_layout,
        "topology": "matrix",
        "matrix_high": hi,
        "matrix_low": lo,
        "crossover_hz": float(crossover_hz) if crossover_hz is not None else None,
        "sample_rate": sample_rate,
        "lfe_gain_db": float(lfe_gain_db) if lfe_gain_db is not None else 0.0,
        "channel_gain_db": dict(channel_gain_db or {}),
        "channel_delay_samples": dict(channel_delay_samples or {}),
    }, None, notes
