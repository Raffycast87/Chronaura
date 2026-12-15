"""Components, benchmark, phase5 and developer controller for ChronAura Studio API v1."""
from __future__ import annotations

import base64
import json
import os
import re
import stat
import zipfile
from pathlib import Path


class ComponentsController:
    """Handles component uploads, imports, qualifications, promotions, benchmarks and phase 5 execution."""

    def __init__(self, lab_workspace, imported_components_fn, import_candidate_fn, import_official_package_fn,
                 qualify_component_fn, promote_official_fn, capture_hardware_target_fn, load_target_fn,
                 save_target_fn, developer_authorized_fn, start_cpu_benchmark_fn, start_phase5_campaign_fn,
                 simulation_enabled_fn, filter_catalog_path, simulation_state_fn=None, load_json_fn=None,
                 staged_path_fn=None, parse_config_fn=None, persist_staged_patch_fn=None, sim_default_config=None):
        self._lab_workspace = lab_workspace
        self._imported_components = imported_components_fn
        self._import_candidate = import_candidate_fn
        self._import_official_package = import_official_package_fn
        self._qualify_component = qualify_component_fn
        self._promote_official = promote_official_fn
        self._capture_target = capture_hardware_target_fn
        self._load_target = load_target_fn
        self._save_target = save_target_fn
        self._developer_authorized = developer_authorized_fn
        self._start_cpu_benchmark = start_cpu_benchmark_fn
        self._start_phase5_campaign = start_phase5_campaign_fn
        self._sim_enabled = simulation_enabled_fn
        self._filter_catalog = filter_catalog_path
        self._simulation_state = simulation_state_fn
        self._load_json = load_json_fn
        self._staged_path = staged_path_fn
        self._parse_config = parse_config_fn
        self._persist_patch = persist_staged_patch_fn
        self._sim_default_config = sim_default_config

    def handle_post(self, path: str, body: dict | None, headers: dict | None):
        if path == "/api/v1/phase5/run":
            if body != {}:
                return 400, {"error": "la campagna Phase 5 non accetta parametri dal client"}, None
            if not self._sim_enabled():
                return 409, {"error": "la campagna Phase 5 è consentita soltanto con Sandbox virtuale attivo", "engine_untouched": True}, None
            result = self._start_phase5_campaign()
            return 202 if result.get("state") == "running" else 200, {"ok": True, "campaign": result, "sandbox_only": True, "native_engine_touched": False}, None

        if path == "/api/v1/benchmark/run":
            if body not in ({}, None):
                return 400, {"error": "il benchmark non accetta parametri dal client"}, None
            result = self._start_cpu_benchmark()
            code = 202 if result.get("state") == "running" else (503 if result.get("state") in ("unavailable", "failed") else 200)
            return code, result, None

        if path in ("/api/v1/developer/hardware-target/capture", "/api/v1/components/qualify", "/api/v1/components/promote"):
            token = (headers or {}).get("X-ChronAura-Developer-Token", "")
            if not self._developer_authorized(token):
                return 403, {"error": "azione riservata al proprietario ChronAura; Developer Mode non autorizzato"}, None
            if path == "/api/v1/developer/hardware-target/capture":
                if body is None or set(body) - {"label"}:
                    return 400, {"error": "inviare un JSON con il solo campo opzionale label"}, None
                try:
                    profile = self._capture_target(body.get("label", "ChronAura local target"))
                    self._save_target(profile)
                    return 201, {"ok": True, "hardware_target": profile, "qualification_required": True}, None
                except (OSError, ValueError) as exc:
                    return 500, {"error": "impossibile salvare Hardware Target", "detail": str(exc)}, None
            if body is None:
                return 400, {"error": "JSON non valido"}, None
            kind_map = {"filter": "filters", "eq": "eq"}
            if path == "/api/v1/components/qualify":
                if set(body) != {"kind", "id", "report"}:
                    return 400, {"error": "inviare kind, id e report"}, None
                if body.get("kind") not in kind_map:
                    return 400, {"error": "qualifica dati consentita per filter o eq; i modulatori richiedono kernel C++ integrato"}, None
                try:
                    result = self._qualify_component(kind_map[body["kind"]], body.get("id"), body.get("report"), self._load_target())
                    return 200, {"ok": True, "component": result, "runtime_eligible": True}, None
                except (ValueError, OSError) as exc:
                    return 409, {"error": str(exc)}, None
            if set(body) != {"kind", "id"} or body.get("kind") not in kind_map:
                return 400, {"error": "inviare kind (filter/eq) e id; i modulatori richiedono kernel C++ integrato"}, None
            try:
                result = self._promote_official(kind_map[body["kind"]], body.get("id"))
                return 201, {"ok": True, "official_release": result, "state": "signed-package-created"}, None
            except (ValueError, OSError, RuntimeError) as exc:
                return 409, {"error": str(exc)}, None
        if path == "/api/v1/components/upload":
            if body is None or set(body) != {"kind", "filename", "data_base64"}:
                return 400, {"error": "inviare kind, filename e data_base64"}, None
            kind, filename, encoded = body.get("kind"), body.get("filename"), body.get("data_base64")
            if kind not in ("filter", "eq") or not isinstance(filename, str) or not filename.lower().endswith('.zip') or not isinstance(encoded, str):
                return 400, {"error": "upload consentito solo per pacchetti ZIP FIR o EQ del Virtual DAC Lab"}, None
            try:
                package = base64.b64decode(encoded, validate=True)
                if not package or len(package) > 5_000_000: raise ValueError('pacchetto ZIP vuoto o oltre 5 MB')
                with zipfile.ZipFile(__import__('io').BytesIO(package), 'r') as z:
                    infos = z.infolist()
                    if not 2 <= len(infos) <= 4 or sum(x.file_size for x in infos) > 5_000_000: raise ValueError('contenuto ZIP fuori limiti')
                    names = []
                    for info in infos:
                        name = info.filename
                        mode = (info.external_attr >> 16) & 0o170000
                        if info.is_dir() or Path(name).name != name or name in ('', '.', '..') or mode == stat.S_IFLNK:
                            raise ValueError('percorso o link non ammesso nel pacchetto ZIP')
                        names.append(name)
                    if len(set(names)) != len(names) or 'candidate.json' not in names: raise ValueError('candidate.json assente o nomi duplicati')
                    from strict_json import loads_strict
                    meta = loads_strict(z.read('candidate.json'), max_bytes=1_000_000)
                    if not isinstance(meta, dict): raise ValueError('metadati candidato non validi')
                    cid = meta.get('candidate_id')
                    if not isinstance(cid, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{2,63}', cid): raise ValueError('candidate_id non valido')
                    if kind == 'filter':
                        artifact = meta.get('file'); expected_suffix = '.caf'; digest = meta.get('sha256'); folder = self._lab_workspace / 'candidates' / 'filters' / cid
                        if meta.get('kind') != 'fir-caf' or meta.get('verification_pass') is not True: raise ValueError('il CAF non risulta verificato offline')
                    else:
                        artifact = meta.get('caeq_file'); expected_suffix = '.caeq'; digest = meta.get('caeq_sha256'); folder = self._lab_workspace / 'candidates' / 'eq' / cid
                        if meta.get('kind') != 'parametric-eq' or not isinstance(meta.get('bands'), list): raise ValueError('il CAEQ non risulta un candidato valido')
                    if not isinstance(artifact, str) or Path(artifact).name != artifact or not artifact.lower().endswith(expected_suffix) or artifact not in names: raise ValueError('artefatto atteso non presente nel pacchetto')
                    artifact_data = z.read(artifact)
                    import hashlib
                    if hashlib.sha256(artifact_data).hexdigest() != digest: raise ValueError('SHA-256 artefatto non corrispondente')
                    if folder.exists(): raise ValueError('un candidato con questo ID esiste già nel workspace')
                    folder.mkdir(parents=True, exist_ok=False)
                    try:
                        (folder / 'candidate.json').write_text(json.dumps(meta, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
                        (folder / artifact).write_bytes(artifact_data)
                        if kind == 'filter' and 'design-report.json' in names:
                            report = z.read('design-report.json')
                            if len(report) <= 500_000: (folder / (artifact + '.json')).write_bytes(report)
                        imported = self._import_candidate('filters' if kind == 'filter' else 'eq', cid)
                    except Exception:
                        import shutil; shutil.rmtree(folder, ignore_errors=True); raise
                return 201, {"ok": True, "component": imported, "runtime_eligible": imported.get('runtime_eligible', False), "source": "uploaded-lab-package"}, None
            except (ValueError, KeyError, OSError, zipfile.BadZipFile, json.JSONDecodeError, UnicodeDecodeError, base64.binascii.Error) as exc:
                return 400, {"error": str(exc)}, None

            if body is None:
                return 400, {"error": "JSON non valido"}, None
            kind_map = {"filter": "filters", "eq": "eq"}
            if path == "/api/v1/components/qualify":
                if set(body) != {"kind", "id", "report"}:
                    return 400, {"error": "inviare kind, id e report"}, None
                if body.get("kind") not in kind_map:
                    return 400, {"error": "qualifica dati consentita per filter o eq; i modulatori richiedono kernel C++ integrato"}, None
                try:
                    result = self._qualify_component(kind_map[body["kind"]], body.get("id"), body.get("report"), self._load_target())
                    return 200, {"ok": True, "component": result, "runtime_eligible": True}, None
                except (ValueError, OSError) as exc:
                    return 409, {"error": str(exc)}, None


        if path == "/api/v1/components/select":
            body = body if body is not None else (self._json_body() if hasattr(self, "_json_body") else None)
            # wait, select is handled in server or components?
            # Let's check inventory: server.py routes /api/v1/components/select
            # Let's check server.py lines 1146-1171: it handles /api/v1/components/select in server.py or should it be in ComponentsController?
            # Prompt says: "estraendo da studio/server.py le route /api/v1/control, /api/v1/analyzer/mode, /api/v1/components/*, /api/v1/developer/*, /api/v1/benchmark/run e /api/v1/phase5/run"
        if path == "/api/v1/components/select":
            if body is None or set(body) != {"kind", "id"}: return 400, {"error": "inviare kind e id"}, None
            kind, cid = body.get("kind"), body.get("id")
            store = self._imported_components()
            collection = "filters" if kind == "filter" else "eq" if kind == "eq" else None
            if collection is None: return 400, {"error": "selezione consentita per filter o eq"}, None
            sim = self._simulation_state()
            sandbox = bool(sim.get("enabled"))
            item = next((x for x in store[collection] if x.get("id") == cid and (x.get("runtime_eligible") or (sandbox and kind == "eq"))), None)
            if not item: return 404, {"error": "componente non importato o non eleggibile; in Sandbox sono selezionabili soltanto candidati EQ quarantinati"}, None
            previous = dict(sim.get("config") or self._sim_default_config) if sim.get("enabled") else self._load_json(self._staged_path, {})
            if not isinstance(previous, dict): previous = {}
            cfg = dict(self._sim_default_config) if sim.get("enabled") else self._parse_config()
            path_mode = previous.get("path_mode", cfg.get("path_mode", "fir"))
            key = "filter" if kind == "filter" else ("direct_eq" if path_mode == "direct" else "eq")
            if key == "filter" and path_mode == "direct": return 409, {"error": "Direct Path non utilizza FIR"}, None
            patch = {key: item["path"]}
            if kind == "filter":
                target_fp = item.get("target_fingerprint")
                if not isinstance(target_fp, str) or not re.fullmatch(r"[0-9a-f]{64}", target_fp):
                    return 409, {"error": "fingerprint Hardware Target assente o non valido; profilo non applicabile all'Engine"}, None
                patch["component_target_fingerprint"] = target_fp
            saved, in_simulation, persist_error = self._persist_patch(patch)
            if persist_error: return 500, {"error": persist_error}, None
            return 200, {"ok": True, "selected": item, "config_key": key, "applied": False, "simulation": in_simulation, "requires_engine_restart": not in_simulation, "runtime_eligible": bool(item.get("runtime_eligible")), "sandbox_candidate": bool(in_simulation and not item.get("runtime_eligible"))}, None

            # Let's check if /api/v1/components/select is part of /api/v1/components/*. Yes!


        if path == "/api/v1/components/upload":
            if body is None or set(body) != {"kind", "filename", "data_base64"}:
                return 400, {"error": "inviare kind, filename e data_base64"}, None
            kind, filename, encoded = body.get("kind"), body.get("filename"), body.get("data_base64")
            if kind not in ("filter", "eq") or not isinstance(filename, str) or not filename.lower().endswith('.zip') or not isinstance(encoded, str):
                return 400, {"error": "upload consentito solo per pacchetti ZIP FIR o EQ del Virtual DAC Lab"}, None
            try:
                package = base64.b64decode(encoded, validate=True)
                if not package or len(package) > 5_000_000: raise ValueError('pacchetto ZIP vuoto o oltre 5 MB')
                with zipfile.ZipFile(__import__('io').BytesIO(package), 'r') as z:
                    infos = z.infolist()
                    if not 2 <= len(infos) <= 4 or sum(x.file_size for x in infos) > 5_000_000: raise ValueError('contenuto ZIP fuori limiti')
                    names = []
                    for info in infos:
                        name = info.filename
                        mode = (info.external_attr >> 16) & 0o170000
                        if info.is_dir() or Path(name).name != name or name in ('', '.', '..') or mode == stat.S_IFLNK:
                            raise ValueError('percorso o link non ammesso nel pacchetto ZIP')
                        names.append(name)
                    if len(set(names)) != len(names) or 'candidate.json' not in names: raise ValueError('candidate.json assente o nomi duplicati')
                    from strict_json import loads_strict
                    meta = loads_strict(z.read('candidate.json'), max_bytes=1_000_000)
                    if not isinstance(meta, dict): raise ValueError('metadati candidato non validi')
                    cid = meta.get('candidate_id')
                    if not isinstance(cid, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{2,63}', cid): raise ValueError('candidate_id non valido')
                    if kind == 'filter':
                        artifact = meta.get('file'); expected_suffix = '.caf'; digest = meta.get('sha256'); folder = self._lab_workspace / 'candidates' / 'filters' / cid
                        if meta.get('kind') != 'fir-caf' or meta.get('verification_pass') is not True: raise ValueError('il CAF non risulta verificato offline')
                    else:
                        artifact = meta.get('caeq_file'); expected_suffix = '.caeq'; digest = meta.get('caeq_sha256'); folder = self._lab_workspace / 'candidates' / 'eq' / cid
                        if meta.get('kind') != 'parametric-eq' or not isinstance(meta.get('bands'), list): raise ValueError('il CAEQ non risulta un candidato valido')
                    if not isinstance(artifact, str) or Path(artifact).name != artifact or not artifact.lower().endswith(expected_suffix) or artifact not in names: raise ValueError('artefatto atteso non presente nel pacchetto')
                    artifact_data = z.read(artifact)
                    import hashlib
                    if hashlib.sha256(artifact_data).hexdigest() != digest: raise ValueError('SHA-256 artefatto non corrispondente')
                    if folder.exists(): raise ValueError('un candidato con questo ID esiste già nel workspace')
                    folder.mkdir(parents=True, exist_ok=False)
                    try:
                        (folder / 'candidate.json').write_text(json.dumps(meta, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
                        (folder / artifact).write_bytes(artifact_data)
                        if kind == 'filter' and 'design-report.json' in names:
                            report = z.read('design-report.json')
                            if len(report) <= 500_000: (folder / (artifact + '.json')).write_bytes(report)
                        imported = self._import_candidate('filters' if kind == 'filter' else 'eq', cid)
                    except Exception:
                        import shutil; shutil.rmtree(folder, ignore_errors=True); raise
                return 201, {"ok": True, "component": imported, "runtime_eligible": imported.get('runtime_eligible', False), "source": "uploaded-lab-package"}, None
            except (ValueError, KeyError, OSError, zipfile.BadZipFile, json.JSONDecodeError, UnicodeDecodeError, base64.binascii.Error) as exc:
                return 400, {"error": str(exc)}, None


        if path == "/api/v1/components/import-official":
            if body is None or set(body) != {"filename", "data_base64"}:
                return 400, {"error": "inviare filename e data_base64"}, None
            filename, encoded = body.get("filename"), body.get("data_base64")
            if not isinstance(filename, str) or not filename.lower().endswith('.chronaurapkg') or not isinstance(encoded, str):
                return 400, {"error": "richiesto pacchetto .chronaurapkg firmato"}, None
            try:
                package = base64.b64decode(encoded, validate=True)
                if len(package) > 5_000_000: raise ValueError('pacchetto oltre 5 MB')
                public_key = os.environ.get('CHRONAURA_OFFICIAL_PUBLIC_KEY', str(Path(__file__).resolve().parent.parent / 'keys' / 'chronaura-official-public.pem'))
                result = self._import_official_package(package, public_key)
                return 201, {"ok": True, "component": result, "runtime_eligible": False,
                             "source": "official-signature-verified-local-qualification-required"}, None
            except (ValueError, OSError, RuntimeError, zipfile.BadZipFile, json.JSONDecodeError, UnicodeDecodeError, base64.binascii.Error) as exc:
                return 400, {"error": str(exc)}, None

        if path == "/api/v1/components/import":
            if body is None or set(body) != {"kind", "candidate_id"}:
                return 400, {"error": "inviare kind e candidate_id"}, None
            kind_map = {"filter": "filters", "eq": "eq", "modulator": "modulators"}
            if body.get("kind") not in kind_map: return 400, {"error": "kind deve essere filter, eq o modulator"}, None
            try:
                result = self._import_candidate(kind_map[body["kind"]], body.get("candidate_id"))
                return 201, {"ok": True, "component": result, "runtime_eligible": result.get("runtime_eligible", False)}, None
            except (ValueError, OSError) as exc:
                return 400, {"error": str(exc)}, None

            if set(body) != {"kind", "id"} or body.get("kind") not in kind_map:
                return 400, {"error": "inviare kind (filter/eq) e id; i modulatori richiedono kernel C++ integrato"}, None
            try:
                result = self._promote_official(kind_map[body["kind"]], body.get("id"))
                return 201, {"ok": True, "official_release": result, "state": "signed-package-created"}, None
            except (ValueError, OSError, RuntimeError) as exc:
                return 409, {"error": str(exc)}, None
