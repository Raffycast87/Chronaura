"""MC input auto-switch listener (MC-GUI-01 / TV container changes).

Behaves like an AV receiver input monitor: it observes the *received*
capture-stream geometry (channels / sample rate) from read-only evidence
(`/proc/asound/card<N>/stream*` running params, falling back to the MC
engine negotiated status) and, when the container changes underneath the
running engine (e.g. TV film 5.1@48k -> advert 2ch@44.1k), it AUTOMATICALLY
applies the matching configuration through the existing validated path
(staged -> Safety/Guardian -> root broker -> engine restart). The operator
never has to reconfigure by hand.

Fail-closed rules (no silent fallback, ever):
- New geometry is normalized with `multichannel.validate_mc_block`; any
  rejection leaves the running engine untouched and is recorded as a blocker.
- Auto-apply requires Guardian evidence: the candidate playback/capture
  format checks must be `compatible` against a real device probe. Missing
  evidence (`needs-verification`) or `incompatible` probe data blocks the
  switch; the engine keeps running as-is and the reason is surfaced.
- 2-channel input belongs to the frozen stereo engine: the listener stops
  the MC engine and starts the qualified stereo engine (never
  `channels=2` through the MC path).
- Anti-flapping: a new geometry must be stable for `stable_polls`
  consecutive polls, and applies are rate-limited by `cooldown_s`.
- Compressed bitstream essence (MC-DEC-01 probe, when a sample source is
  available to the watcher): a confirmed IEC61937 AC-3/E-AC-3/DTS/TrueHD
  geometry is a MEASURED essence, never a container guess. Until the
  separate non-realtime decode worker exists (own qualification ID), such
  essence is `blocked` with an explicit reason -- no PCM geometry is
  invented from the 2ch S/PDIF container and no engine reconfiguration is
  applied on burst data. Plain PCM probe results fall through to the
  container-geometry path unchanged.

Disabled by default (`CHRONAURA_MC_LISTENER=1` opts in); when disabled the
module is inert and stereo behaviour is byte-identical.

This module is Control Plane only: no DSP realtime work, no ALSA PCM open,
no stereo engine file is touched.
"""
from __future__ import annotations

import re
import threading
import time
from pathlib import Path

from multichannel import MC_LAYOUTS, layout_channels, validate_mc_block

try:  # MC-DEC-01 essence probe (pure Control-Plane parsing, no device I/O)
    import codec_demux
except Exception:  # pragma: no cover - probe is additive, never fatal here
    codec_demux = None

# Essence codecs whose IEC61937 bursts must be DECODED before any PCM
# routing exists. A confirmed burst of these types blocks auto-switch.
COMPRESSED_CODECS = ("ac3", "eac3", "dts", "truehd")

# channel count -> canonical layout label (only where unambiguous). Used only
# when the operator has NOT forced a layout in the current mc block: the
# operator-forced output layout always wins (see build_candidate_mc).
_LAYOUT_BY_CHANNELS = {3: "3.0", 4: "4.0", 5: "5.0", 6: "5.1", 8: "7.1"}

_RATE_RE = re.compile(r"(?:rate|sample[_ ]?rate|frequenc\w*)[^0-9]{0,24}?(\d{4,6})", re.I)
_CH_RE = re.compile(r"(?:channels?|canali)[^0-9]{0,24}?(\d{1,2})\b", re.I)
# HDMI/USB capture cards often print e.g. "48000 Hz, 6 ch" in the running section
_COMPACT_RE = re.compile(r"(\d{4,6})\s*hz[^0-9]{0,16}?(\d{1,2})\s*ch\b", re.I)


def parse_running_stream_params(text: str):
    """Extract (rate_hz, channels) from an ALSA stream* dump, or None.

    Accepts the common spellings used by kernel stream files and HDMI
    capture descriptors. Returns None when the dump carries only capability
    lists (no concrete running geometry) -- guessing is forbidden.
    """
    if not text:
        return None
    m = _COMPACT_RE.search(text)
    if m:
        return int(m.group(1)), int(m.group(2))
    rate = _RATE_RE.search(text)
    ch = _CH_RE.search(text)
    if rate and ch:
        return int(rate.group(1)), int(ch.group(1))
    return None


def _read(path: Path):
    try:
        return path.read_text(errors="replace")
    except OSError:
        return None


def read_capture_stream_facts(config: dict):
    """Read-only probe of the capture card running-stream geometry.

    Returns {"rate_hz": int, "channels": int, "source": path} or None when
    no readable concrete geometry exists (never inferred from device name).
    Mirrors hardware_advisor card resolution against /proc/asound/cards.
    """
    cards_text = _read(Path("/proc/asound/cards")) or ""
    idx = None
    match = str(config.get("capture_match") or "")
    if cards_text and match:
        for line in cards_text.splitlines():
            m = re.match(r"\s*(\d+)\s*\[(.*?)\]\s*:(.*)", line)
            if m and (match in m.group(2) or match in m.group(3) or match in line):
                idx = int(m.group(1))
                break
    if idx is None:
        dev = config.get("capture_dev")
        if dev is not None and str(dev).strip().isdigit():
            idx = int(str(dev).strip())
    if idx is None:
        return None
    base = Path(f"/proc/asound/card{idx}")
    if not base.is_dir():
        return None
    candidates = []
    dev = config.get("capture_dev")
    if dev is not None and str(dev).strip().isdigit():
        candidates.append(base / f"stream{int(str(dev).strip())}")
    candidates.extend(sorted(p for p in base.glob("stream*") if p.is_file()))
    for path in candidates:
        params = parse_running_stream_params(_read(path) or "")
        if params:
            return {"rate_hz": params[0], "channels": params[1], "source": str(path)}
    return None


# Canonical detected layout per PCM channel count (GUI autoscan contract).
_LAYOUT_BY_DETECTED_CHANNELS = {2: "2.0", 3: "3.0", 4: "4.0", 5: "5.0", 6: "5.1", 7: "6.1", 8: "7.1"}
_SIM_CODECS = ("pcm", "ac3", "eac3", "dts", "truehd")


def parse_simulated_geometry(text):
    """Parse an explicitly declared Sandbox input geometry.

    Format: ``[codec:]channels@rate_hz`` (codec defaults to ``pcm``).
    Returns (geometry|None, reason|None); malformed input fails closed and
    is never guessed. Only ever consulted by the server while the virtual
    Sandbox is enabled -- it can never masquerade as a hardware measurement
    because the published ``source`` stays ``simulated-input``.
    """
    raw = str(text or "").strip().lower()
    if not raw:
        return None, "nessuna geometria simulata dichiarata"
    codec = "pcm"
    body = raw
    if ":" in raw:
        codec, body = raw.split(":", 1)
        codec = codec.strip()
        if codec not in _SIM_CODECS:
            return None, f"codec simulato non ammesso: {codec!r}"
    if "@" not in body:
        return None, "geometria simulata senza sample rate (atteso canali@rate)"
    ch_txt, rate_txt = body.split("@", 1)
    try:
        channels = int(ch_txt.strip())
        rate = int(rate_txt.strip())
    except ValueError:
        return None, "geometria simulata non numerica (atteso canali@rate)"
    if not (2 <= channels <= 8 and 8000 <= rate <= 192000):
        return None, f"geometria simulata fuori range: {channels} canali @{rate} Hz"
    return {"codec": codec, "channels": channels, "sample_rate": rate}, None


def _valid_rate(value):
    return isinstance(value, int) and 8000 <= value <= 192000


def build_input_stream(observed=None, essence=None, simulated=None):
    """Normalize the detected input geometry for the Studio GUI autoscan.

    Single fail-closed contract consumed by ``channel_mapper.js``
    (``setInputStream``): ``detected`` is true ONLY with measured evidence
    -- a confirmed IEC61937 essence geometry (MC-DEC-01 bursts), a concrete
    running capture-stream geometry from /proc/asound, or an explicitly
    declared simulated geometry (Sandbox only, sourced as such). A plain
    PCM hint from the essence probe (no bursts found) is NOT a detection:
    with no concrete geometry the result stays honestly undetected and no
    layout is ever invented from a device name or a container.
    """
    base = {"detected": False, "codec": "none", "label": "Nessun segnale",
            "channels": 0, "sampleRateHz": None, "layout": None,
            "source": None, "reason": None}
    # 1) Confirmed compressed essence wins: its geometry is measured from
    #    burst headers, never from the 2ch S/PDIF container around it.
    if isinstance(essence, dict) and essence.get("codec") in COMPRESSED_CODECS:
        channels = essence.get("channels")
        rate = essence.get("sample_rate")
        if isinstance(channels, int) and 2 <= channels <= 8 and _valid_rate(rate):
            layout = essence.get("layout") or _LAYOUT_BY_DETECTED_CHANNELS.get(channels)
            return {"detected": True, "codec": essence["codec"],
                    "label": f"{essence['codec'].upper()} {layout} (essenza rilevata)",
                    "channels": channels, "sampleRateHz": rate,
                    "layout": layout, "source": "essence-probe", "reason": None}
        return {**base, "codec": essence.get("codec") or "none",
                "label": "Probe essenza non conclusivo",
                "reason": "essenza compressa senza geometria confermata valida"}
    if isinstance(essence, dict) and essence.get("reason"):
        return {**base, "label": "Probe essenza non conclusivo",
                "reason": str(essence["reason"])}
    # 2) Declared simulated geometry (Sandbox only; source stays explicit).
    if isinstance(simulated, dict) and simulated.get("channels"):
        channels = int(simulated["channels"])
        layout = _LAYOUT_BY_DETECTED_CHANNELS.get(channels)
        codec = str(simulated.get("codec") or "pcm")
        return {"detected": True, "codec": codec,
                "label": f"{codec.upper()} {layout} (ingresso simulato Sandbox)",
                "channels": channels, "sampleRateHz": simulated.get("sample_rate"),
                "layout": layout, "source": "simulated-input", "reason": None}
    if isinstance(simulated, dict) and simulated.get("reason"):
        return {**base, "label": "Ingresso simulato non valido",
                "reason": str(simulated["reason"])}
    # 3) Concrete running capture-stream geometry (PCM container).
    if isinstance(observed, dict) and observed.get("channels") is not None:
        channels = observed.get("channels")
        rate = observed.get("rate_hz")
        if isinstance(channels, int) and 2 <= channels <= 8 and _valid_rate(rate):
            layout = _LAYOUT_BY_DETECTED_CHANNELS.get(channels)
            return {"detected": True, "codec": "pcm",
                    "label": f"PCM {layout} (contenitore capture)",
                    "channels": channels, "sampleRateHz": rate,
                    "layout": layout, "source": "capture-stream", "reason": None}
        return {**base, "label": "Geometria ingresso non leggibile",
                "reason": f"geometria capture fuori range: {channels!r} canali @{rate!r} Hz"}
    return base


def probe_sample_words(words, *, confirm_bursts=2):
    """Run the MC-DEC-01 probe on captured S/PDIF subframe words.

    Returns (geometry|None, reason|None). This performs no device access:
    ``words`` must come from an already-available, non-realtime sample source
    supplied by the caller. A PCM result is a hint only; compressed results
    are measured essence and are blocked by plan_switch until the separate
    decode worker is qualified.
    """
    if codec_demux is None:
        return None, "codec_demux non disponibile"
    try:
        return codec_demux.probe_geometry(words, confirm_bursts=confirm_bursts)
    except Exception as exc:  # fail closed, never guess from malformed samples
        return None, f"probe essenza non riuscito: {exc}"


def build_candidate_mc(current_mc, observed):
    """Build the normalized MC block for a >=3ch observed geometry.

    Preserves the operator's topology/gain/delay/crossover where they remain
    valid for the new channel count and rate; a bass-management crossover
    that no longer fits (<0.45*fs) downgrades the topology to identity
    (documented in the plan notes) instead of emitting an invalid block.
    Returns (normalized|None, reason|None, notes[list]).
    """
    channels = int(observed["channels"])
    rate = int(observed["rate_hz"])
    notes = []
    current = current_mc if isinstance(current_mc, dict) else {}
    topology = current.get("topology", "identity")
    if topology in ("bass_management", "downmix_stereo") and channels != 6:
        notes.append(f"topology {topology} richiede 6 canali: identity per {channels} canali")
        topology = "identity"
    block = {"channels": channels, "topology": topology, "sample_rate": rate}
    # The operator forces the OUTPUT layout: preserve the layout already set
    # in the current mc block whenever it is still coherent with the observed
    # channel count (e.g. forced "2.2" on a 4ch container, "3.1" on 4ch).
    # Only when no coherent forced layout exists do we fall back to the
    # canonical label for the channel count; never invent a layout that the
    # validator would reject.
    forced = current.get("layout")
    if forced in MC_LAYOUTS and layout_channels(forced) == channels:
        block["layout"] = forced
        if forced != _LAYOUT_BY_CHANNELS.get(channels):
            notes.append(f"layout forzato dall'operatore preservato: {forced}")
    elif forced:
        notes.append(f"layout forzato {forced!r} incoerente con {channels} canali: "
                     f"etichetta canonica per conteggio")
        layout = _LAYOUT_BY_CHANNELS.get(channels)
        if layout in MC_LAYOUTS:
            block["layout"] = layout
    else:
        layout = _LAYOUT_BY_CHANNELS.get(channels)
        if layout in MC_LAYOUTS:
            block["layout"] = layout
    if topology == "bass_management":
        crossover = current.get("crossover_hz", 80.0)
        try:
            crossover = float(crossover)
        except (TypeError, ValueError):
            crossover = 80.0
        if crossover < 0.45 * rate:
            block["crossover_hz"] = crossover
        else:
            notes.append("crossover esistente fuori range per il nuovo rate: identity")
            block["topology"] = topology = "identity"
    if current.get("lfe_gain_db"):
        block["lfe_gain_db"] = current["lfe_gain_db"]
    for key in ("channel_gain_db", "channel_delay_samples"):
        raw = current.get(key) or {}
        if isinstance(raw, dict):
            kept = {str(k): v for k, v in raw.items()
                    if str(k).isdigit() and int(k) < channels}
            if kept:
                block[key] = kept
            elif raw:
                notes.append(f"{key}: indici fuori dal nuovo conteggio canali rimossi")
    norm, reason = validate_mc_block(block)
    return norm, reason, notes


def plan_switch(current_mc, current_rate, observed, essence=None):
    """Pure decision: what should happen for this observed geometry?

    Returns a dict: kind in {"none","mc","stereo","blocked"} plus payload.
    "none" = observed matches the applied configuration already.
    A confirmed compressed ``essence`` geometry blocks the switch: the
    S/PDIF container geometry alone must not masquerade as decoded PCM.
    """
    if isinstance(essence, dict) and essence.get("codec") in COMPRESSED_CODECS:
        layout = essence.get("layout") or f"{essence.get('channels')}ch"
        return {"kind": "blocked",
                "reason": (f"essenza compressa rilevata ({essence.get('codec')} "
                           f"{layout} @{essence.get('sample_rate')} Hz, "
                           f"{essence.get('bursts_confirmed')} burst confermati): "
                           "nessun worker di decodifica qualificato -- "
                           "nessuna geometria PCM inventata dal contenitore S/PDIF"),
                "essence": essence}
    if isinstance(essence, dict) and essence.get("reason"):
        return {"kind": "blocked",
                "reason": f"probe essenza non conclusivo: {essence['reason']}",
                "essence": essence}
    try:
        channels = int(observed["channels"])
        rate = int(observed["rate_hz"])
    except (KeyError, TypeError, ValueError):
        return {"kind": "blocked", "reason": "geometria ingresso non leggibile"}
    if not (8000 <= rate <= 192000):
        return {"kind": "blocked", "reason": f"sample rate ingresso fuori range: {rate} Hz"}
    if channels == 2:
        if current_mc is None and current_rate == rate:
            return {"kind": "none"}
        return {"kind": "stereo", "capture_rate": rate}
    if channels < 2 or channels > 8:
        return {"kind": "blocked",
                "reason": f"canali ingresso non supportati ({channels}); nessun fallback silenzioso"}
    # >=3 channels -> MC path. Never invent an MC topology when the operator
    # has not configured one: without a current validated block there is no
    # mixer profile to preserve, so the engine stays untouched (blocker).
    if not isinstance(current_mc, dict) or "channels" not in current_mc:
        return {"kind": "blocked",
                "reason": "geometria multicanale rilevata ma nessun blocco 'mc' "
                          "configurato dall'operatore: nessuna topologia inventata"}
    norm, reason, notes = build_candidate_mc(current_mc, observed)
    if norm is None:
        return {"kind": "blocked", "reason": reason or "blocco multicanale non valido"}
    if (isinstance(current_mc, dict)
            and int(current_mc.get("channels", -1)) == channels
            and (current_mc.get("sample_rate") or current_rate) == rate
            and norm["topology"] == current_mc.get("topology", "identity")):
        return {"kind": "none"}
    return {"kind": "mc", "mc": norm, "notes": notes}


def guardian_gate(candidate_checks):
    """True only with positive probe evidence for playback AND capture."""
    states = {c.get("id"): c.get("state") for c in (candidate_checks or [])}
    return states.get("playback-format") == "compatible" and \
        states.get("capture-format") == "compatible"


class McInputWatcher:
    """Polling watcher with debounce + cooldown. Callbacks are injected so
    the core state machine is fully testable offline (no ALSA, no broker).
    """

    def __init__(self, *, observe_fn, current_fn, guardian_fn, apply_fn,
                 essence_fn=None, poll_s=2.0, stable_polls=3,
                 cooldown_s=10.0, enabled=True):
        self._observe = observe_fn          # () -> observed|None
        self._essence = essence_fn          # () -> (geometry|None, reason|None)|None
        self._current = current_fn          # () -> (mc_block|None, rate|None)
        self._guardian = guardian_fn        # (plan) -> list[check]|None
        self._apply = apply_fn              # (plan) -> (ok: bool, detail: str)
        self._poll_s = max(0.2, float(poll_s))
        self._stable_needed = max(1, int(stable_polls))
        self._cooldown_s = max(0.0, float(cooldown_s))
        self._enabled = bool(enabled)
        self._thread = None
        self._stop = threading.Event()
        self._candidate = None
        self._candidate_polls = 0
        self._last_apply_at = 0.0
        self.events = []                    # bounded history, newest last
        self._last_essence = None

    def _essence_now(self):
        """Normalized essence dict for plan_switch, or None (no sample tap)."""
        if self._essence is None:
            return None
        try:
            raw = self._essence()
        except Exception:
            return {"reason": "probe essenza non riuscito"}
        if raw is None:
            return None
        if isinstance(raw, tuple) and len(raw) == 2:
            geo, reason = raw
            if geo is not None:
                return dict(geo)
            return {"reason": reason} if reason else None
        return raw if isinstance(raw, dict) else None

    # -- state machine (one poll; returns event dict or None) -------------
    def poll_once(self, now=None):
        now = time.monotonic() if now is None else now
        observed = self._observe()
        essence = self._essence_now()
        self._last_essence = essence
        if not observed:
            self._candidate, self._candidate_polls = None, 0
            return None
        essence_key = None
        if isinstance(essence, dict):
            essence_key = (essence.get("codec"), essence.get("channels"),
                           essence.get("sample_rate"), essence.get("reason"))
        key = (int(observed["rate_hz"]), int(observed["channels"]), essence_key)
        if key == self._candidate:
            self._candidate_polls += 1
        else:
            self._candidate, self._candidate_polls = key, 1
        if self._candidate_polls < self._stable_needed:
            return None
        current_mc, current_rate = self._current()
        plan = plan_switch(current_mc, current_rate, observed, essence=essence)
        if plan["kind"] == "none":
            return None
        event = {"observed": observed, "plan": plan["kind"], "at": now,
                 "essence": essence}
        if plan["kind"] == "blocked":
            event.update({"result": "blocked", "detail": plan.get("reason", "")})
            self._record(event)
            self._candidate_polls = 0
            return event
        if now - self._last_apply_at < self._cooldown_s:
            event.update({"result": "cooldown", "detail": "riapplicazione troppo ravvicinata"})
            return event
        checks = self._guardian(plan)
        if not guardian_gate(checks):
            states = {c.get("id"): c.get("state") for c in (checks or [])}
            event.update({"result": "blocked",
                          "detail": "Guardian senza evidenza probe compatible "
                                    f"(playback={states.get('playback-format')}, "
                                    f"capture={states.get('capture-format')}): "
                                    "motore lasciato invariato"})
            self._record(event)
            self._candidate_polls = 0
            return event
        ok, detail = self._apply(plan)
        event.update({"result": "applied" if ok else "blocked", "detail": detail})
        if ok:
            self._last_apply_at = now
            self._candidate_polls = 0
        self._record(event)
        return event

    def _record(self, event):
        self.events.append(event)
        del self.events[:-50]

    def snapshot(self):
        return {
            "enabled": self._enabled,
            "running": bool(self._thread and self._thread.is_alive()),
            "candidate": self._candidate,
            "candidate_polls": self._candidate_polls,
            "essence": self._last_essence,
            "events": self.events[-10:],
        }

    def start(self):
        if not self._enabled or (self._thread and self._thread.is_alive()):
            return
        self._thread = threading.Thread(target=self._loop, name="mc-input-listener", daemon=True)
        self._thread.start()

    def _loop(self):
        while not self._stop.is_set():
            try:
                self.poll_once()
            except Exception:
                pass  # a watcher fault must never disturb the audio path
            self._stop.wait(self._poll_s)

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3)
