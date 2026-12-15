"""Control API controller for ChronAura Studio API v1."""
from __future__ import annotations

import os
import re


class ControlController:
    """Handles live runtime control commands and analyzer mode switches."""

    def __init__(self, status_path, control_path, filter_catalog, control_lock, read_text_fn, load_json_fn):
        self._status_path = status_path
        self._control_path = control_path
        self._filter_catalog = filter_catalog
        self._lock = control_lock
        self._read_text = read_text_fn
        self._load_json = load_json_fn

    def handle_post(self, path: str, body: dict | None):
        if path == "/api/v1/control":
            if body is None or set(body) != {"cmd", "value"}:
                return 400, {"error": "inviare cmd e value"}, None
            cmd, value = body.get("cmd"), body.get("value")
            st = self._load_json(self._status_path, None)
            if st is None:
                return 409, {"error": "engine non collegato"}, None
            engine, dsp = st.get("engine", {}), st.get("dsp", {})
            mode, out_mode, bits = engine.get("path_mode", "fir"), engine.get("output_mode", "pcm"), dsp.get("bits")
            if cmd == "eq":
                if mode == "direct": return 409, {"error": "EQ Direct richiede riavvio in questa RC"}, None
                if value not in ("off", "on"): return 400, {"error": "valore EQ live deve essere off oppure on"}, None
            elif cmd == "gain_db":
                try: gain = float(value)
                except (TypeError, ValueError): return 400, {"error": "gain non numerico"}, None
                if not -24.0 <= gain <= 0.0: return 400, {"error": "gain fuori intervallo -24..0 dB"}, None
                value = f"{gain:.2f}"
                if mode == "direct": return 409, {"error": "gain non applicabile in Direct Bit-Perfect"}, None
            elif cmd == "dither":
                if value == "on": value = "tpdf"
                if value not in ("off", "tpdf", "tpdf_ns1", "tpdf_ns2", "hp_tpdf", "hp_tpdf_ns1", "hp_tpdf_ns2"): return 400, {"error": "dither_mode non riconosciuto"}, None
                if mode != "fir" or out_mode != "pcm" or bits not in (16, 24, 32): return 409, {"error": "Dither live disponibile solo nel percorso PCM DSP a 16, 24 o 32 bit"}, None
            elif cmd == "eq_auto":
                if mode == "direct": return 409, {"error": "Auto-headroom EQ non applicabile in Direct"}, None
                if value not in ("on", "off"): return 400, {"error": "eq_auto deve essere on oppure off"}, None
            elif cmd == "filter":
                if mode == "direct": return 409, {"error": "Direct Path non usa filtri FIR"}, None
                if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{5,64}\.caf", value): return 400, {"error": "nome CAF non valido"}, None
                catalog = self._load_json(self._filter_catalog, {}).get("filters", {})
                if value not in catalog: return 400, {"error": "filtro non presente nel catalogo runtime"}, None
                active_l = ((dsp.get("filter") or {}).get("oversampling"))
                candidate_l = catalog[value].get("oversampling")
                if active_l != candidate_l: return 409, {"error": "oversampling diverso: serve riaprire ALSA e riavviare il motore"}, None
            else:
                return 400, {"error": "comando live non supportato"}, None
            try:
                with self._lock:
                    current = self._read_text(self._control_path) or ""
                    seq = max((int(line.split("=", 1)[1].strip()) for line in current.splitlines() if line.strip().startswith("seq=")), default=0) + 1
                    self._control_path.parent.mkdir(parents=True, exist_ok=True)
                    tmp = self._control_path.with_suffix(self._control_path.suffix + ".tmp")
                    tmp.write_text(f"seq={seq}\ncmd={cmd}\nvalue={value}\n", encoding="utf-8")
                    os.replace(tmp, self._control_path)
                return 202, {"ok": True, "sequence": seq, "cmd": cmd, "value": value, "state": "pending-engine-ack"}, None
            except OSError as exc:
                return 500, {"error": "impossibile inviare comando runtime", "detail": str(exc)}, None

        if path == "/api/v1/analyzer/mode":
            if body is None or set(body) != {"mode"}:
                return 400, {"error": "inviare un JSON con il solo campo mode"}, None
            mode = body.get("mode")
            if mode not in ("off", "scope"):
                return 400, {"error": "mode deve essere off oppure scope"}, None
            if not self._status_path.is_file():
                return 409, {"error": "engine non collegato", "reason": "il comando Analyzer richiede status.json del motore attivo"}, None
            try:
                with self._lock:
                    current = self._read_text(self._control_path) or ""
                    seq = max((int(line.split("=", 1)[1].strip()) for line in current.splitlines() if line.strip().startswith("seq=")), default=0) + 1
                    self._control_path.parent.mkdir(parents=True, exist_ok=True)
                    tmp = self._control_path.with_suffix(self._control_path.suffix + ".tmp")
                    tmp.write_text(f"seq={seq}\ncmd=analyzer_mode\nvalue={mode}\n", encoding="utf-8")
                    os.replace(tmp, self._control_path)
                return 202, {"ok": True, "mode": mode, "sequence": seq, "applied": "pending engine acknowledgement"}, None
            except OSError as exc:
                return 500, {"error": "impossibile inviare il comando Analyzer", "detail": str(exc)}, None

        return None
