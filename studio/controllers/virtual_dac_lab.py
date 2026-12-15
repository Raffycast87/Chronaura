"""Virtual DAC Lab controller for the ChronAura Studio Control API v1."""
from __future__ import annotations

import re
import base64
import binascii
from pathlib import Path

from strict_json import read_json_file


class VirtualDacLabController:
    """Handles all GET and POST endpoints in the virtual-dac-lab family (including binary renders/exports)."""

    def __init__(self, lab_service, physical_patchbay_path):
        self._lab_service = lab_service
        self._physical_patchbay_path = physical_patchbay_path

    def handle_get(self, path: str):
        if path == "/api/v1/virtual-dac-lab/health":
            return 200, self._lab_service.health(), None
        if path == "/api/v1/virtual-dac-lab/jobs":
            return 200, self._lab_service.list_jobs(), None
        if path.startswith("/api/v1/virtual-dac-lab/jobs/") and path.endswith("/log"):
            job_id = path.split("/")[-2]
            try:
                log_data = self._lab_service.get_log(job_id)
            except ValueError as exc:
                return 400, {"error": str(exc)}, None
            if log_data is None:
                return 404, {"error": "log non trovato"}, None
            return 200, log_data, "text/plain; charset=utf-8"
        if path.startswith("/api/v1/virtual-dac-lab/jobs/"):
            job_id = path.rsplit("/", 1)[-1]
            try:
                job = self._lab_service.get_job(job_id)
            except ValueError as exc:
                return 400, {"error": str(exc)}, None
            if job is None:
                return 404, {"error": "job non trovato"}, None
            return 200, job, None
        if path == "/api/v1/virtual-dac-lab/candidates":
            return 200, self._lab_service.list_candidates(), None
        if path == "/api/v1/virtual-dac-lab/sources":
            return 200, self._lab_service.list_sources(), None
        if path.startswith("/api/v1/virtual-dac-lab/renders/"):
            filename = path.rsplit("/", 1)[-1]
            try:
                data = self._lab_service.get_render(filename)
            except ValueError as exc:
                return 400, {"error": str(exc)}, None
            if data is None:
                return 404, {"error": "render non trovato"}, None
            return 200, data, "audio/wav"
        if path.startswith("/api/v1/virtual-dac-lab/exports/"):
            filename = path.rsplit("/", 1)[-1]
            try:
                data = self._lab_service.get_export(filename)
            except ValueError as exc:
                return 400, {"error": str(exc)}, None
            if data is None:
                return 404, {"error": "export non trovato"}, None
            return 200, data, "application/zip"
        return None

    def handle_post(self, path: str, body: dict | None):
        if path == "/api/v1/virtual-dac-lab/sources/upload":
            if body is None or set(body) != {"filename", "data_base64"}:
                return 400, {"error": "inviare filename e data_base64"}, None
            filename, encoded = body.get("filename"), body.get("data_base64")
            allowed = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".csv", ".frd", ".txt", ".pdf", ".wav"}
            if not isinstance(filename, str) or Path(filename).name != filename or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_. -]{0,119}", filename) or Path(filename).suffix.lower() not in allowed or not isinstance(encoded, str):
                return 400, {"error": "nome file o estensione sorgente non ammessi"}, None
            try:
                content = base64.b64decode(encoded, validate=True)
                if not content or len(content) > 10_000_000:
                    raise ValueError("file vuoto o superiore a 10 MB")
                inbox = self._lab_service.root / "sources" / "inbox"
                inbox.mkdir(parents=True, exist_ok=True)
                target = inbox / filename
                if target.exists():
                    return 409, {"error": "un file con questo nome esiste già nella inbox; rinominare la sorgente"}, None
                import tempfile
                import os
                fd, temporary = tempfile.mkstemp(prefix="source-", suffix=".upload", dir=str(inbox))
                try:
                    with os.fdopen(fd, "wb") as stream:
                        stream.write(content); stream.flush(); os.fsync(stream.fileno())
                    os.replace(temporary, target)
                finally:
                    try: os.unlink(temporary)
                    except FileNotFoundError: pass
                return 201, {"ok": True, "filename": filename, "size_bytes": len(content), "inbox_only": True}, None
            except (ValueError, OSError, binascii.Error) as exc:
                return 400, {"error": str(exc)}, None
        if path == "/api/v1/virtual-dac-lab/jobs":
            if body is None:
                return 400, {"error": "JSON non valido o dimensione payload non ammessa"}, None
            try:
                return 202, self._lab_service.submit(body), None
            except ValueError as exc:
                return 400, {"error": str(exc)}, None
            except RuntimeError as exc:
                return 409, {"error": str(exc), "engine_untouched": True}, None
        if path.startswith("/api/v1/virtual-dac-lab/jobs/") and path.endswith("/cancel"):
            job_id = path.split("/")[-2]
            try:
                result = self._lab_service.cancel(job_id)
            except ValueError as exc:
                return 400, {"error": str(exc)}, None
            if result is None:
                return 404, {"error": "job non trovato"}, None
            return 200, result, None
        return None
