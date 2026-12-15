"""Config apply and engine control controller for ChronAura Studio API v1."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path


class ConfigApplyController:
    """Handles staged config updates and engine control lifecycle actions."""

    def __init__(self, staged_path, filter_catalog, allowed_modulators, builtin_eq_profiles,
                 simulation_enabled_fn, resolve_audio_endpoint_fn, imported_components_fn,
                 persist_staged_patch_fn, engine_control_helper_path, service_name,
                 safety_fn, active_lab_jobs_fn, load_json_fn, parse_config_fn,
                 canonical_profile_fn, pcm_precision_supported_fn, config_write_lock,
                 scheduler_status_fn=None):
        self._staged_path = staged_path
        self._filter_catalog = filter_catalog
        self._allowed_modulators = allowed_modulators
        self._builtin_eq_profiles = builtin_eq_profiles
        self._sim_enabled = simulation_enabled_fn
        self._resolve_endpoint = resolve_audio_endpoint_fn
        self._imported_components = imported_components_fn
        self._persist_patch = persist_staged_patch_fn
        self._engine_control_helper = engine_control_helper_path
        self._service_name = service_name
        self._safety_fn = safety_fn
        self._active_lab_jobs_fn = active_lab_jobs_fn
        self._load_json = load_json_fn
        self._parse_config = parse_config_fn
        self._canonical_profile = canonical_profile_fn
        self._pcm_precision_supported = pcm_precision_supported_fn
        self._lock = config_write_lock
        self._scheduler_status = scheduler_status_fn or (lambda: {})

    def handle_put(self, path: str, body: dict | None):
        if path == "/api/v1/config/staged":
            if body is None:
                return 400, {"error": "JSON non valido o dimensione non ammessa"}, None
            staged = {}
            cpu_keys = {"cpu_capture", "cpu_dsp", "cpu_control", "rt_capture", "rt_dsp"}
            allowed = {"path_mode", "capture_rate", "direct_eq", "direct_asrc", "direct_clock_monitor", "pcm_direct_bits", "filter", "output_mode", "dsd_modulator", "eq", "gain_db", "drift", "bits", "pcm_container_bits", "dither", "dither_mode", "eq_auto_headroom", "capture_endpoint", "playback_endpoint", "mc"} | cpu_keys
            if set(body) - allowed:
                return 400, {"error": "parametro non ammesso", "rejected": sorted(set(body) - allowed)}, None
            if cpu_keys.intersection(body) and self._sim_enabled():
                return 409, {"error": "CPU Scheduler nativo non è simulato; nessuna assegnazione CPU è stata salvata", "simulation": True}, None
            for key in ("cpu_capture", "cpu_dsp", "cpu_control"):
                if key not in body:
                    continue
                value = body[key]
                if value == "auto":
                    staged[key] = "auto"
                    continue
                if type(value) is int:
                    cpu_id = value
                elif isinstance(value, str) and re.fullmatch(r"-?\d+", value):
                    cpu_id = int(value)
                else:
                    return 400, {"error": f"{key} deve essere auto, -1 o un ID CPU intero"}, None
                if cpu_id < -1 or cpu_id > 1023:
                    return 400, {"error": f"{key} fuori intervallo; ammessi auto, -1 o 0..1023"}, None
                staged[key] = cpu_id
            for key in ("rt_capture", "rt_dsp"):
                if key not in body:
                    continue
                value = body[key]
                if type(value) is int:
                    priority = value
                elif isinstance(value, str) and re.fullmatch(r"\d+", value):
                    priority = int(value)
                else:
                    return 400, {"error": f"{key} deve essere un intero 0..99"}, None
                if not 0 <= priority <= 99:
                    return 400, {"error": f"{key} fuori intervallo 0..99"}, None
                staged[key] = priority
            if "capture_endpoint" in body:
                resolved = self._resolve_endpoint(body["capture_endpoint"], "capture")
                if not resolved:
                    return 409, {"error": "endpoint di ingresso non più disponibile o privo di direzione capture; aggiornare l'enumerazione"}, None
                staged["capture_match"], staged["capture_dev"] = resolved[0], resolved[1]
            if "playback_endpoint" in body:
                resolved = self._resolve_endpoint(body["playback_endpoint"], "playback")
                if not resolved:
                    return 409, {"error": "endpoint di uscita non più disponibile o privo di direzione playback; aggiornare l'enumerazione"}, None
                staged["playback_match"], staged["playback_dev"] = resolved[0], resolved[1]
            if "path_mode" in body:
                mode = body["path_mode"]
                if mode not in ("fir", "direct", "pcm_direct"):
                    return 400, {"error": "path_mode deve essere fir, direct o pcm_direct"}, None
                if mode == "pcm_direct" and not self._sim_enabled():
                    return 409, {"error": "PCM Direct Auto è disponibile solo nel Sandbox virtuale; il backend Engine nativo non la supporta ancora"}, None
                staged["path_mode"] = mode
            if "capture_rate" in body:
                try: rate = int(body["capture_rate"])
                except (TypeError, ValueError): return 400, {"error": "capture_rate deve essere un intero in Hz"}, None
                if not 8000 <= rate <= 192000: return 400, {"error": "capture_rate fuori intervallo 8000..192000 Hz"}, None
                staged["capture_rate"] = rate
            if "pcm_direct_bits" in body:
                if not self._sim_enabled(): return 409, {"error": "i formati PCM Direct simulati sono disponibili solo nel Sandbox"}, None
                try: valid_bits = int(body["pcm_direct_bits"])
                except (TypeError, ValueError): return 400, {"error": "pcm_direct_bits deve essere 16, 24 o 32"}, None
                if valid_bits not in (16, 24, 32): return 400, {"error": "pcm_direct_bits deve essere 16, 24 o 32"}, None
                staged["pcm_direct_bits"] = valid_bits
            if "direct_eq" in body:
                val = body["direct_eq"]
                imp_eq = {x.get("path") for x in self._imported_components().get("eq", []) if x.get("runtime_eligible")}
                if val not in self._builtin_eq_profiles and val not in imp_eq:
                    return 400, {"error": "direct_eq non riconosciuto o EQ non importato"}, None
                staged["direct_eq"] = val
            if "direct_asrc" in body:
                if not isinstance(body["direct_asrc"], bool): return 400, {"error": "direct_asrc deve essere booleano"}, None
                staged["direct_asrc"] = body["direct_asrc"]
            if "direct_clock_monitor" in body:
                if not isinstance(body["direct_clock_monitor"], bool): return 400, {"error": "direct_clock_monitor deve essere booleano"}, None
                staged["direct_clock_monitor"] = body["direct_clock_monitor"]
            if "filter" in body:
                flt = body["filter"]
                cat = self._load_json(self._filter_catalog, {}).get("filters", {})
                imp = self._imported_components().get("filters", [])
                imp_paths = {x.get("path") for x in imp if x.get("runtime_eligible")}
                sbox_paths = {x.get("path") for x in imp} if self._sim_enabled() else set()
                if not isinstance(flt, str) or (flt not in cat and flt not in imp_paths and flt not in sbox_paths):
                    return 400, {"error": "filtro non presente nel catalogo o nel Component Manager; i candidati non qualificati sono selezionabili solo nel Sandbox"}, None
                staged["filter"] = flt
            if "output_mode" in body:
                om = body["output_mode"]
                if om not in ("pcm", "dsd256"): return 400, {"error": "output_mode deve essere pcm o dsd256"}, None
                staged["output_mode"] = om
            if "dsd_modulator" in body:
                mod = self._canonical_profile(body["dsd_modulator"]) if isinstance(body["dsd_modulator"], str) else ""
                if mod not in self._allowed_modulators: return 400, {"error": "profilo modulatore non riconosciuto"}, None
                staged["dsd_modulator"] = mod
            if "eq" in body:
                eq_val = body["eq"]
                imp_items = self._imported_components().get("eq", [])
                imp_eq = {x.get("path") for x in imp_items if x.get("runtime_eligible")}
                sbox_eq = {x.get("path") for x in imp_items} if self._sim_enabled() else set()
                if eq_val not in self._builtin_eq_profiles and eq_val not in imp_eq and eq_val not in sbox_eq:
                    return 400, {"error": "EQ non riconosciuto; i candidati non qualificati sono selezionabili soltanto nel Sandbox"}, None
                staged["eq"] = eq_val

            if "bits" in body:
                try: b = int(body["bits"])
                except (TypeError, ValueError): return 400, {"error": "bits deve essere 16, 24 oppure 32"}, None
                if b not in (16, 24, 32): return 400, {"error": "bits deve essere 16, 24 oppure 32"}, None
                staged["bits"] = b
            if "pcm_container_bits" in body:
                try: cb = int(body["pcm_container_bits"])
                except (TypeError, ValueError): return 400, {"error": "pcm_container_bits deve essere 16, 24 oppure 32"}, None
                if cb not in (16, 24, 32): return 400, {"error": "pcm_container_bits deve essere 16, 24 oppure 32"}, None
                staged["pcm_container_bits"] = cb
            if "dither" in body and "dither_mode" in body:
                return 400, {"error": "inviare dither_mode oppure il vecchio boolean dither, non entrambi"}, None
            # Persist only the canonical dither_mode: the root broker rejects a
            # staged file containing both the legacy boolean and dither_mode.
            if "dither" in body:
                if not isinstance(body["dither"], bool): return 400, {"error": "dither deve essere booleano"}, None
                staged["dither_mode"] = "tpdf" if body["dither"] else "off"
            if "dither_mode" in body:
                dm = body["dither_mode"]
                if dm not in ("off", "tpdf", "tpdf_ns1", "tpdf_ns2", "hp_tpdf", "hp_tpdf_ns1", "hp_tpdf_ns2"):
                    return 400, {"error": "dither_mode non riconosciuto"}, None
                staged["dither_mode"] = dm
            if "eq_auto_headroom" in body:
                if not isinstance(body["eq_auto_headroom"], bool): return 400, {"error": "eq_auto_headroom deve essere booleano"}, None
                staged["eq_auto_headroom"] = body["eq_auto_headroom"]
            if "gain_db" in body:
                try: gain = float(body["gain_db"])
                except (TypeError, ValueError): return 400, {"error": "gain_db non numerico"}, None
                if not (-60.0 <= gain <= 0.0): return 400, {"error": "gain_db fuori intervallo -60..0 dB"}, None
                staged["gain_db"] = round(gain, 2)
            if "drift" in body:
                if not isinstance(body["drift"], bool): return 400, {"error": "drift deve essere booleano"}, None
                staged["drift"] = body["drift"]
            if "mc" in body:
                from multichannel import validate_mc_block
                _norm, _reason = validate_mc_block(body["mc"])
                if _reason is not None:
                    return 400, {"error": _reason}, None
                # Persist JSON-serializable canonical form (string indices).
                _norm["channel_gain_db"] = {str(k): v for k, v in _norm["channel_gain_db"].items()}
                _norm["channel_delay_samples"] = {str(k): v for k, v in _norm["channel_delay_samples"].items()}
                if isinstance(_norm.get("output_assignment"), dict):
                    _norm["output_assignment"] = {str(k): v for k, v in _norm["output_assignment"].items()}
                if _norm.get("sample_rate") is None:
                    _norm.pop("sample_rate", None)
                staged["mc"] = _norm
            previous, in_simulation, persist_error = self._persist_patch(staged)
            if persist_error:
                inv_cfg = "Direct Path" in persist_error or "precisione PCM valida incompatibile" in persist_error
                return 400 if inv_cfg else 500, {"error": persist_error}, None
            return 200, {
                "ok": True, "staged": previous, "applied": False,
                "simulation": in_simulation,
                "note": "Salvato nel sandbox virtuale; nessun file runtime o dispositivo audio modificato." if in_simulation else "Configurazione staged salvata; non applicata al motore."
            }, None
        return None

    def handle_post(self, path: str, body: dict | None):
        if path == "/api/v1/cpu-scheduler/validate":
            if body is None:
                return 400, {"error": "JSON non valido o dimensione non ammessa"}, None
            if not isinstance(body, dict):
                return 400, {"error": "il payload deve essere un oggetto JSON"}, None
            if self._sim_enabled():
                return 409, {"error": "validazione CPU nativa non disponibile nel Sandbox virtuale", "simulation": True}, None
            return self._validate_cpu_scheduler(body)
        if path in ("/api/v1/cpu-scheduler/apply", "/api/v1/cpu-scheduler/rollback"):
            if body not in (None, {}):
                return 400, {"error": "l'operazione non accetta parametri"}, None
            if self._sim_enabled():
                return 409, {"error": "operazione CPU nativa disabilitata nel Sandbox virtuale", "engine_untouched": True, "simulation": True}, None
            with self._lock:
                if path.endswith("/apply"):
                    _, validation, _ = self._validate_cpu_scheduler({})
                    if not validation["valid"]:
                        return 422, {"error": "configurazione CPU non valida", "validation": validation}, None
                    if not validation["applicable"]:
                        return 409, {"error": "configurazione CPU non applicabile con la topologia verificata disponibile", "validation": validation}, None
                action = "apply-cpu-staged" if path.endswith("/apply") else "rollback-cpu"
                return self._run_engine_helper(action)
        if self._sim_enabled() and path in (
            "/api/v1/config/apply", "/api/v1/engine/start", "/api/v1/engine/stop",
            "/api/v1/engine/restart",
        ):
            if path in ("/api/v1/engine/start", "/api/v1/engine/restart") and self._active_lab_jobs_fn():
                verb = "avvio" if path.endswith("/start") else "riavvio"
                return 409, {"error": f"{verb} Engine bloccato: Virtual DAC Lab Worker attivo",
                             "lab_jobs_active": len(self._active_lab_jobs_fn()), "engine_untouched": True, "simulation": True}, None
            return 409, {"error": "operazione disabilitata: Sandbox virtuale attivo", "engine_untouched": True, "simulation": True}, None
        if path == "/api/v1/config/apply":
            with self._lock:
                staged = self._load_json(self._staged_path, {})
                if isinstance(staged, dict) and any(key in staged for key in ("cpu_capture", "cpu_dsp", "cpu_control", "rt_capture", "rt_dsp")):
                    _, validation, _ = self._validate_cpu_scheduler({})
                    if not validation["valid"]:
                        return 422, {"error": "configurazione CPU staged non valida", "validation": validation}, None
                    if not validation["applicable"]:
                        return 409, {"error": "configurazione CPU staged non applicabile con la topologia verificata disponibile", "validation": validation}, None
                # Fail-closed preflight (TST-096): evaluate Safety on the effective
                # staged config BEFORE touching the Engine broker. An incompatible
                # config must leave a running Engine connected and untouched.
                effective = self._parse_config()
                if isinstance(staged, dict):
                    effective.update(staged)
                safety = self._safety_fn()
                if not safety.get("can_start"):
                    return 409, {"error": "Safety Interlock: applicazione bloccata", "safety": safety}, None
                return self._run_engine_helper("apply-staged")
        if path == "/api/v1/engine/start":
            if self._active_lab_jobs_fn():
                return 409, {"error": "avvio Engine bloccato: Virtual DAC Lab Worker attivo", "lab_jobs_active": len(self._active_lab_jobs_fn())}, None
            safety = self._safety_fn()
            if not safety.get("can_start"):
                return 409, {"error": "Safety Interlock: avvio bloccato", "safety": safety}, None
            return self._run_engine_helper("start")
        if path == "/api/v1/engine/stop":
            return self._run_engine_helper("stop")
        if path == "/api/v1/engine/restart":
            if self._active_lab_jobs_fn():
                return 409, {"error": "riavvio Engine bloccato: Virtual DAC Lab Worker attivo", "lab_jobs_active": len(self._active_lab_jobs_fn())}, None
            safety = self._safety_fn()
            if not safety.get("can_start"):
                return 409, {"error": "Safety Interlock: riavvio bloccato", "safety": safety}, None
            return self._run_engine_helper("restart")
        return None

    def _validate_cpu_scheduler(self, body):
        allowed = {"cpu_capture", "cpu_dsp", "cpu_control", "rt_capture", "rt_dsp"}
        rejected = sorted(set(body) - allowed)
        if rejected:
            return 400, {"error": "parametro CPU Scheduler non ammesso", "rejected": rejected}, None

        effective = self._parse_config()
        staged = self._load_json(self._staged_path, {})
        if isinstance(staged, dict):
            effective.update(staged)
        effective.update(body)
        normalized = {}
        errors = []
        warnings = []
        for key in ("cpu_capture", "cpu_dsp", "cpu_control"):
            value = effective.get(key, "auto")
            if value == "auto":
                normalized[key] = "auto"
            elif type(value) is int:
                cpu_id = value
                normalized[key] = cpu_id
            elif isinstance(value, str) and re.fullmatch(r"-?\d+", value):
                cpu_id = int(value)
                normalized[key] = cpu_id
            else:
                errors.append(f"{key}: valore non valido")
                continue
            if normalized[key] != "auto" and not -1 <= normalized[key] <= 1023:
                errors.append(f"{key}: ID CPU fuori intervallo -1..1023")
        for key in ("rt_capture", "rt_dsp"):
            value = effective.get(key, 0)
            if type(value) is int:
                priority = value
            elif isinstance(value, str) and re.fullmatch(r"\d+", value):
                priority = int(value)
            else:
                errors.append(f"{key}: valore non valido")
                continue
            if not 0 <= priority <= 99:
                errors.append(f"{key}: priorità fuori intervallo 0..99")
            else:
                normalized[key] = priority

        runtime = self._scheduler_status()
        placement = ((runtime or {}).get("startup") or {}).get("thread_placement") or {}
        topology = placement.get("topology") or {}
        allowed_cpus = topology.get("allowed_logical_cpus")
        topology_verified = (
            topology.get("allowed_state") in ("verified", "verified_current_thread_group")
            and topology.get("topology_state") in ("verified", "verified_current_thread_group")
            and isinstance(allowed_cpus, list)
            and bool(allowed_cpus)
        )
        # Engine-stopped fallback (operator could not assign CPUs before start):
        # opzioni da topologia dell'host Studio via sched_getaffinity quando
        # lo status Engine non pubblica ancora thread_placement. La verifica
        # finale resta all'avvio Engine (placement fail-closed in C++).
        host_cpus = []
        if not topology_verified:
            try:
                host_cpus = sorted(os.sched_getaffinity(0))  # type: ignore[attr-defined]
            except Exception:
                host_cpus = []
        topology_usable = topology_verified or bool(host_cpus)
        if host_cpus and not topology_verified:
            allowed_cpus = host_cpus
        manual_cpu_ids = [
            normalized[key] for key in ("cpu_capture", "cpu_dsp", "cpu_control")
            if isinstance(normalized.get(key), int) and normalized[key] >= 0
        ]
        if topology_usable:
            for key in ("cpu_capture", "cpu_dsp", "cpu_control"):
                cpu_id = normalized.get(key)
                if isinstance(cpu_id, int) and cpu_id >= 0 and cpu_id not in allowed_cpus:
                    errors.append(f"{key}: CPU {cpu_id} non consentita dalla topologia Engine rilevata")
        elif manual_cpu_ids:
            warnings.append("Topologia Engine non verificata: le assegnazioni manuali restano da verificare all'avvio.")
        if normalized.get("rt_capture", 0) > 0 or normalized.get("rt_dsp", 0) > 0:
            warnings.append("Permessi e applicazione della priorità RT sono verificati dal processo Engine all'avvio, non da Studio.")
        if not errors and not topology_verified:
            warnings.append("Il profilo automatico verrà risolto dall'Engine all'avvio; la topologia corrente non è disponibile.")

        payload = {
            "ok": not errors,
            "valid": not errors,
            "applicable": not errors and (topology_usable or not manual_cpu_ids),
            "settings": normalized,
            "topology": {
                "state": topology.get("topology_state", "unavailable"),
                "allowed_state": topology.get("allowed_state", "unavailable"),
                "allowed_logical_cpus": allowed_cpus if isinstance(allowed_cpus, list) else [],
                "source": ("Engine status thread_placement" if topology_verified
                       else ("Studio host sched_getaffinity (Engine fermo: verifica all'avvio)" if host_cpus else "unavailable")),
            },
            "priority_permission_check": "Engine startup",
            "errors": errors,
            "warnings": warnings,
        }
        return 200, payload, None

    def _run_engine_helper(self, action):
        if not self._engine_control_helper.is_file():
            return 503, {"error": "helper root non installato", "detail": "verificare che il control helper ChronAura sia installato e autorizzato dal servizio Studio"}, None
        try:
            sudo_bin = shutil.which("sudo") or "sudo"
            proc = subprocess.run([sudo_bin, "-n", str(self._engine_control_helper), action], capture_output=True, text=True, timeout=12, check=False)
            payload = {"ok": proc.returncode == 0, "action": action, "stdout": (proc.stdout or "")[-4000:], "stderr": (proc.stderr or "")[-4000:]}
            if proc.returncode != 0:
                # Surface the broker's precise refusal reason (e.g. Direct+DSD
                # rate gate) as `error` so the GUI can show it instead of a
                # generic failure. Broker prints "chronaura-2.3-ctl: <reason>".
                reason = ""
                for line in reversed((proc.stderr or "").strip().splitlines()):
                    line = line.strip()
                    if line:
                        reason = line.split("chronaura-2.3-ctl:", 1)[-1].strip() or line
                        break
                payload["error"] = reason or f"helper {action} rifiutato (rc={proc.returncode})"
                payload["detail"] = payload["error"]
            return 200 if proc.returncode == 0 else 409, payload, None
        except (OSError, subprocess.TimeoutExpired) as exc:
            return 503, {"error": "control helper non disponibile", "detail": str(exc)}, None

