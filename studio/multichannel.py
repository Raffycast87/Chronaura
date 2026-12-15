"""Multichannel (MC-ENG-01/MC-GUI-01) Control Plane validation.

Additive to the stereo staged contract: keys under the ``mc`` namespace are
validated fail-closed here; the stereo keys and payload are untouched. The
validated block is rendered to the ``mc = ...`` line consumed by
``chronaura_mc_engine`` (see dsp-evolution/src/chronaura_mc_engine.cpp).
No stereo Engine file or DSP kernel is involved.
"""
from __future__ import annotations

import math

MC_CHANNEL_MIN = 3
MC_CHANNEL_MAX = 8
# Operator-forced output layouts ("<base>.<sub>"): the operator sets the
# output configuration explicitly; the listener/validation never invents a
# different topology from the input container. A layout is only valid when
# base+sub == channels (3..8). 7.2 would be 9ch > MC_MAX and is deliberately
# absent; 2.0 belongs to the frozen stereo engine, never to this path.
MC_LAYOUTS = ("2.1", "2.2", "3.0", "3.1", "3.2", "4.0", "4.1", "4.2",
              "5.0", "5.1", "5.2", "6.1", "7.0", "7.1")
# MC-ROUTE-01 stereo downmix destination: a 2.0 FORCED OUTPUT of the MC
# engine via an explicit normalized matrix (topology="matrix",
# output_channels=2). It is never an identity/bass_management/downmix_stereo
# layout: those keep requiring channels==6 (5.1) as before.
MC_STEREO_DOWNMIX_LAYOUT = "2.0"


def layout_channels(layout):
    """Total device channels implied by a '<base>.<sub>' layout, or None."""
    if not isinstance(layout, str):
        return None
    parts = layout.split(".")
    if len(parts) != 2:
        return None
    try:
        base, sub = int(parts[0]), int(parts[1])
    except ValueError:
        return None
    if str(base) != parts[0] or str(sub) != parts[1] or base < 1 or sub < 0:
        return None
    return base + sub
MC_TOPOLOGIES = ("identity", "bass_management", "downmix_stereo", "matrix")
MC_CROSSOVER_MIN_HZ = 10.0
MC_GAIN_MIN_DB = -60.0
MC_GAIN_MAX_DB = 12.0
MC_DELAY_MAX_SAMPLES = 8191
MC_MATRIX_COEFF_MAX = 4.0  # |coeff| bound, mirrored by mc_router/broker/C++


def _num(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) \
        and math.isfinite(float(value))


def _validate_matrix(raw, rows, cols, label):
    """Validate an explicit out x in coefficient matrix; (norm, reason|None)."""
    if raw is None:
        return None, f"mc.{label} mancante per topology=matrix"
    if not isinstance(raw, (list, tuple)) or len(raw) != rows:
        return None, f"mc.{label} deve avere {rows} righe (output_channels)"
    norm = []
    for r, row in enumerate(raw):
        if not isinstance(row, (list, tuple)) or len(row) != cols:
            return None, f"mc.{label}[{r}] deve avere {cols} colonne (channels)"
        out_row = []
        for c, v in enumerate(row):
            if not _num(v) or abs(float(v)) > MC_MATRIX_COEFF_MAX:
                return None, f"mc.{label}[{r}][{c}] fuori range (|coeff| <= {MC_MATRIX_COEFF_MAX:g})"
            out_row.append(float(v))
        norm.append(out_row)
    return norm, None


def _validate_indexed(raw, channels, label, kind):
    """Validate {index: value} channel maps; returns (norm, reason|None)."""
    if raw is None:
        return {}, None
    if not isinstance(raw, dict):
        return None, f"mc.{label} deve essere un oggetto {{indice: valore}}"
    norm = {}
    for key, value in raw.items():
        try:
            idx = int(key)
        except (TypeError, ValueError):
            return None, f"mc.{label}: indice non valido: {key!r}"
        if not (0 <= idx < channels):
            return None, f"mc.{label}[{idx}] fuori range canali (0..{channels - 1})"
        if kind == "gain":
            if not _num(value) or not (MC_GAIN_MIN_DB <= float(value) <= MC_GAIN_MAX_DB):
                return None, f"mc.{label}[{idx}] fuori range (-60..+12)"
            norm[idx] = float(value)
        else:
            if not isinstance(value, int) or isinstance(value, bool) \
                    or not (0 <= value <= MC_DELAY_MAX_SAMPLES):
                return None, f"mc.{label}[{idx}] fuori range (0..{MC_DELAY_MAX_SAMPLES})"
            norm[idx] = int(value)
    return norm, None


def validate_mc_block(raw) -> tuple[dict | None, str | None]:
    """Validate an ``mc`` staged block. Returns (normalized, None) or (None, reason).

    fail-closed: unknown keys, malformed types, or out-of-range values are
    rejected with a readable reason; nothing is defaulted silently except
    the documented crossover default of the bass-management topology.
    """
    if not isinstance(raw, dict):
        return None, "blocco multicanale 'mc' non valido: atteso un oggetto JSON"
    # MC-PATCH-01 (additive, optional): physical output binding, legacy
    # single-device form (playback_endpoint + {logical: slot}). MC-ENG-02
    # multi-device form: playback_devices [endpoint, ...] (index 0 =
    # master clock) + output_assignment {logical: {endpoint, slot}}.
    # The two forms are mutually exclusive; assignment requires one form.
    allowed = {"channels", "layout", "topology", "crossover_hz", "lfe_gain_db",
               "channel_gain_db", "channel_delay_samples", "sample_rate",
               "output_channels", "matrix_high", "matrix_low",
               "playback_endpoint", "playback_devices", "output_assignment"}
    unknown = set(raw) - allowed
    if unknown:
        return None, f"chiavi multicanale sconosciute: {sorted(unknown)}"
    channels = raw.get("channels")
    if not isinstance(channels, int) or isinstance(channels, bool):
        return None, "mc.channels mancante o non intero: obbligatorio (3..8)"
    if channels == 2:
        return None, ("mc.channels=2 appartiene al motore stereo qualificato "
                      "(chronaura_engine); il motore multicanale richiede >=3")
    if channels < MC_CHANNEL_MIN or channels > MC_CHANNEL_MAX:
        return None, f"mc.channels fuori range supportato ({MC_CHANNEL_MIN}..{MC_CHANNEL_MAX})"
    layout = raw.get("layout")
    topology = raw.get("topology", "identity")
    if layout == MC_STEREO_DOWNMIX_LAYOUT and topology != "matrix":
        return None, ("mc.layout='2.0' ammesso solo con topology='matrix' "
                      "(downmix stereo esplicito, output_channels=2); "
                      "per l'identita 2.0 usare il motore stereo qualificato")
    allowed_layouts = MC_LAYOUTS + ((MC_STEREO_DOWNMIX_LAYOUT,)
                                     if topology == "matrix" else ())
    if layout is not None and layout not in allowed_layouts:
        return None, f"mc.layout non supportato: {layout!r} (ammessi: {', '.join(allowed_layouts)})"
    if layout is not None and topology != "matrix" and layout_channels(layout) != channels:
        return None, (f"mc.layout={layout!r} incoerente con mc.channels={channels} "
                      f"(attesi {layout_channels(layout)} canali): layout e channels "
                      f"devono essere impostati in coppia dall'operatore")
    if topology not in MC_TOPOLOGIES:
        return None, f"mc.topology non supportata: {topology!r}"
    if topology in ("bass_management", "downmix_stereo") and channels != 6:
        return None, f"mc.topology={topology} richiede channels=6 (layout 5.1)"
    # MC-ROUTE-01: explicit matrix topology. `channels` is the decoded
    # source count, `layout`/`output_channels` the forced operator output.
    # The layout<->channels coherence above applies to non-matrix blocks;
    # for matrix the output count must match the forced layout instead.
    output_channels = raw.get("output_channels")
    matrix_high = matrix_low = None
    if topology == "matrix":
        if (not isinstance(output_channels, int) or isinstance(output_channels, bool)
                or not (1 <= output_channels <= MC_CHANNEL_MAX)):
            return None, "mc.output_channels non valido (1..8) per topology=matrix"
        if layout is not None and layout_channels(layout) != output_channels:
            return None, (f"mc.layout={layout!r} incoerente con "
                          f"mc.output_channels={output_channels} (attesi "
                          f"{layout_channels(layout)} canali)")
        if layout == MC_STEREO_DOWNMIX_LAYOUT and output_channels != 2:
            return None, ("mc.layout='2.0' richiede output_channels=2 "
                          "(downmix stereo esplicito MC-ROUTE-01)")
        matrix_high, reason = _validate_matrix(
            raw.get("matrix_high"), output_channels, channels, "matrix_high")
        if reason:
            return None, reason
        matrix_low, reason = _validate_matrix(
            raw.get("matrix_low"), output_channels, channels, "matrix_low")
        if reason:
            return None, reason
    elif output_channels is not None:
        return None, "mc.output_channels ammesso solo con topology=matrix"
    crossover = raw.get("crossover_hz", 80.0)
    if topology == "bass_management":
        if not _num(crossover) or not (MC_CROSSOVER_MIN_HZ <= float(crossover) < 200000.0):
            return None, "mc.crossover_hz fuori range valido"
        crossover = float(crossover)
    elif topology == "matrix":
        if raw.get("crossover_hz") is None:
            crossover = None
        else:
            if not _num(crossover) or not (MC_CROSSOVER_MIN_HZ <= float(crossover) < 200000.0):
                return None, "mc.crossover_hz fuori range valido"
            crossover = float(crossover)
            has_low = any(any(v != 0.0 for v in row) for row in matrix_low)
            if not has_low:
                return None, "mc.crossover_hz presente ma matrix_low è nulla (nessuna banda bassa instradata)"
    else:
        crossover = None
    sample_rate = raw.get("sample_rate")
    if sample_rate is not None:
        if not isinstance(sample_rate, int) or isinstance(sample_rate, bool) \
                or not (8000 <= sample_rate <= 192000):
            return None, "mc.sample_rate fuori range (8000..192000)"
        if topology in ("bass_management", "matrix") and crossover is not None \
                and not crossover < 0.45 * sample_rate:
            return None, "mc.crossover_hz fuori range valido per sample_rate"
    lfe_gain = raw.get("lfe_gain_db", 0.0)
    if not _num(lfe_gain) or not (MC_GAIN_MIN_DB <= float(lfe_gain) <= MC_GAIN_MAX_DB):
        return None, "mc.lfe_gain_db fuori range (-60..+12)"
    gains, reason = _validate_indexed(raw.get("channel_gain_db"), channels,
                                      "channel_gain_db", "gain")
    if reason:
        return None, reason
    delays, reason = _validate_indexed(raw.get("channel_delay_samples"), channels,
                                       "channel_delay_samples", "delay")
    if reason:
        return None, reason
    # MC-PATCH-01 / MC-ENG-02: optional physical binding. Two mutually
    # exclusive forms; output_assignment requires exactly one form:
    #   legacy single-device: playback_endpoint + {logical: slot}
    #   multi-device: playback_devices (index 0 = master clock) +
    #     {logical: {"endpoint": str, "slot": int}}; devices beyond the
    #     master are ASRC followers whose fault never stops the engine.
    # Unassigned outputs are silent (declared, never silently rerouted).
    playback_endpoint = raw.get("playback_endpoint")
    playback_devices = raw.get("playback_devices")
    assignment_raw = raw.get("output_assignment")
    norm_assignment = None
    norm_devices = None
    out_count = output_channels if topology == "matrix" and output_channels \
        else (2 if topology == "downmix_stereo" else channels)
    if playback_endpoint is not None and playback_devices is not None:
        return None, ("mc.playback_endpoint e mc.playback_devices sono "
                      "alternativi: scegliere una sola forma di binding")
    if assignment_raw is None and (playback_endpoint is not None
                                   or playback_devices is not None):
        return None, ("mc.output_assignment richiesto insieme alla forma di "
                      "binding playback (endpoint/devices) MC-PATCH-01/MC-ENG-02")
    if assignment_raw is not None and playback_endpoint is None \
            and playback_devices is None:
        return None, ("mc.output_assignment richiede mc.playback_endpoint "
                      "(forma singola) oppure mc.playback_devices (MC-ENG-02)")
    if assignment_raw is not None:
        # Index range only here: legacy values are validated by the
        # indexed helper below; multi-device values are dicts validated
        # per-entry in their own branch (never through the delay helper).
        if not isinstance(assignment_raw, dict):
            return None, "mc.output_assignment deve essere un oggetto {indice: valore}"
        for key in assignment_raw:
            try:
                idx = int(key)
            except (TypeError, ValueError):
                return None, f"mc.output_assignment: indice non valido: {key!r}"
            if not (0 <= idx < out_count):
                return None, (f"mc.output_assignment[{idx}] fuori range "
                              f"canali output (0..{out_count - 1})")
        if playback_devices is not None:
            if not isinstance(playback_devices, list) \
                    or not (2 <= len(playback_devices) <= MC_CHANNEL_MAX) \
                    or any(not isinstance(d, str) or not d.strip()
                           for d in playback_devices) \
                    or len(set(playback_devices)) != len(playback_devices):
                return None, ("mc.playback_devices non valido: lista 2..8 di "
                              "endpoint distinti (indice 0 = master clock)")
            norm_devices = list(playback_devices)
            norm_assignment = {}
            used_slots = set()
            for key, entry in assignment_raw.items():
                idx = int(key)
                if not isinstance(entry, dict) or set(entry) != {"endpoint", "slot"}:
                    return None, ("mc.output_assignment (multi-device): ogni "
                                  "voce deve essere {endpoint, slot}")
                ep, slot = entry["endpoint"], entry["slot"]
                if ep not in norm_devices:
                    return None, (f"mc.output_assignment[{idx}].endpoint "
                                  "non presente in mc.playback_devices")
                if not isinstance(slot, int) or isinstance(slot, bool) \
                        or not (0 <= slot <= MC_CHANNEL_MAX - 1):
                    return None, f"mc.output_assignment[{idx}].slot fuori range (0..7)"
                if (ep, slot) in used_slots:
                    return None, "mc.output_assignment: slot hardware duplicati"
                used_slots.add((ep, slot))
                norm_assignment[idx] = {"endpoint": ep, "slot": int(slot)}
        else:
            if not isinstance(playback_endpoint, str) or not playback_endpoint.strip():
                return None, "mc.playback_endpoint non valido (stringa non vuota richiesta)"
            _, reason = _validate_indexed(assignment_raw, out_count,
                                          "output_assignment", "delay")
            if reason:
                return None, reason
            norm_assignment = {int(k): int(v) for k, v in assignment_raw.items()}
            if len(set(norm_assignment.values())) != len(norm_assignment):
                return None, "mc.output_assignment: slot hardware duplicati"
    if playback_devices is not None and assignment_raw is None:
        return None, ("mc.output_assignment richiesto insieme alla forma di "
                      "binding playback (endpoint/devices) MC-PATCH-01/MC-ENG-02")
    return {
        "channels": channels,
        "layout": layout,
        "topology": topology,
        "crossover_hz": crossover,
        "lfe_gain_db": float(lfe_gain),
        "channel_gain_db": gains,
        "channel_delay_samples": delays,
        "sample_rate": raw.get("sample_rate"),
        "output_channels": output_channels,
        "matrix_high": matrix_high,
        "matrix_low": matrix_low,
        "playback_endpoint": playback_endpoint,
        "playback_devices": norm_devices,
        "output_assignment": norm_assignment,
    }, None


def render_mc_config_line(norm: dict) -> str:
    """Render the validated block to the engine ``mc = ...`` line.

    Keys mirror parse_mc_block() in chronaura_mc_engine.cpp exactly, so the
    Guardian, the Control Plane and the engine validate the same contract.
    """
    parts = [f"channels={norm['channels']}"]
    if norm["topology"] == "bass_management":
        parts.append("bass_management=1")
        parts.append(f"crossover_hz={norm['crossover_hz']:g}")
    elif norm["topology"] == "downmix_stereo":
        parts.append("downmix=stereo")
    elif norm["topology"] == "matrix":
        # Explicit matrices (MC-ROUTE-01): only non-zero coefficients are
        # emitted as mh<row>_<col>=v / ml<row>_<col>=v tokens; the C++ parser
        # rebuilds zero-filled matrices and rejects unknown tokens.
        parts.append(f"output_channels={norm['output_channels']}")
        if norm.get("crossover_hz") is not None:
            parts.append(f"crossover_hz={norm['crossover_hz']:g}")
        for mat, prefix in ((norm["matrix_high"], "mh"), (norm["matrix_low"], "ml")):
            for r, row in enumerate(mat):
                for c, v in enumerate(row):
                    if v != 0.0:
                        parts.append(f"{prefix}{r}_{c}={v:g}")
    if norm.get("lfe_gain_db"):
        parts.append(f"lfe_gain_db={norm['lfe_gain_db']:g}")
    for idx, gain in sorted(norm["channel_gain_db"].items()):
        parts.append(f"ch{idx}_gain_db={gain:g}")
    for idx, delay in sorted(norm["channel_delay_samples"].items()):
        parts.append(f"ch{idx}_delay={delay}")
    # MC-PATCH-01/MC-ENG-02: physical binding tokens. Legacy single-device:
    # playback_endpoint=...; oa<logical>=<hw_slot>. Multi-device:
    # playback_devices=ep0|ep1|... (index 0 = master clock);
    # oa<logical>=<device_index>.<hw_slot>. The C++ parser rebuilds the
    # per-device maps; endpoint names are rendered only when present.
    if norm.get("playback_devices"):
        parts.append("playback_devices=" + "|".join(norm["playback_devices"]))
        dev_index = {ep: i for i, ep in enumerate(norm["playback_devices"])}
        for idx, entry in sorted((norm.get("output_assignment") or {}).items()):
            parts.append(f"oa{idx}={dev_index[entry['endpoint']]}.{entry['slot']}")
    elif norm.get("playback_endpoint") is not None:
        parts.append(f"playback_endpoint={norm['playback_endpoint']}")
        for idx, slot in sorted((norm.get("output_assignment") or {}).items()):
            parts.append(f"oa{idx}={slot}")
    return "mc = " + "; ".join(parts)


def mc_required_playback_format(norm: dict, sample_rate: int) -> dict:
    """Guardian mirror of the MC engine playback contract (MC-GUI-01).

    The MC engine opens playback S32_LE @ sample_rate with the configured
    channel count (single device, single clock); capture S16_LE @ sample_rate.
    Channel count is part of the required format and must be checked against
    probe evidence, never inferred from the device name.
    MC-ENG-02 multi-device: `channels_by_device` lists each playback
    device's required channel count (index 0 = master); the top-level
    `channels` stays the master count for legacy checks.
    """
    channels = int(norm["channels"])
    if norm["topology"] == "downmix_stereo":
        out_channels = 2
    elif norm["topology"] == "matrix" and norm.get("output_channels") is not None:
        out_channels = int(norm["output_channels"])
    else:
        out_channels = channels
    result = {
        "format": "S32_LE",
        "rate_hz": int(sample_rate),
        "kind": "mc-pcm",
        "channels": out_channels,
    }
    devices = norm.get("playback_devices")
    assignment = norm.get("output_assignment") or {}
    if devices and assignment and isinstance(next(iter(assignment.values())), dict):
        per_device = [0] * len(devices)
        for entry in assignment.values():
            idx = devices.index(entry["endpoint"])
            per_device[idx] = max(per_device[idx], int(entry["slot"]) + 1)
        result["channels_by_device"] = per_device
        result["channels"] = per_device[0] if per_device else out_channels
        result["kind"] = "mc-pcm-multi"
    return result
