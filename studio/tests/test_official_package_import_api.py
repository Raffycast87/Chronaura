"""Loopback API contract for signed package import and local requalification."""

import base64
import hashlib
import json
import os
import socket
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STUDIO = ROOT / "studio"
sys.path.insert(0, str(STUDIO))

from official_release import generate_keypair, sign_component


def _request(base, path, method="GET", payload=None):
    data = None if payload is None else json.dumps(payload).encode()
    request = urllib.request.Request(
        base + path,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


def _official_filter_package(tmp_path, keys):
    artifact = tmp_path / "test.caf"
    caf = b"CAF1" + struct.pack("<6I", 1, 2, 8, 44100, 0, 0)
    caf += struct.pack("<16d", *(1.0 if index % 8 == 0 else 0.0 for index in range(16)))
    artifact.write_bytes(caf)
    digest = hashlib.sha256(caf).hexdigest()
    manifest = {
        "id": "signed-filter-api-test",
        "kind": "filter",
        "file": artifact.name,
        "sha256": digest,
        "runtime_eligible": True,
        "qualification": {"state": "runtime-qualified", "target_fingerprint": "source-target"},
        "target_fingerprint": "source-target",
    }
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    package = tmp_path / "signed-filter.chronaurapkg"
    sign_component(manifest_path, artifact, keys["private_key"], package)
    return package


def _tamper_artifact(source, destination):
    with zipfile.ZipFile(source) as original, zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED) as changed:
        for name in original.namelist():
            contents = original.read(name)
            if name == "test.caf":
                contents = b"tampered artifact"
            changed.writestr(name, contents)


def test_official_import_api_verifies_signature_and_preserves_quarantine(tmp_path):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    keys = generate_keypair(tmp_path / "keys" / "owner-private.pem", tmp_path / "keys" / "owner-public.pem")
    env = os.environ.copy()
    env.update({
        "CHRONAURA_STUDIO_PORT": str(port),
        "CHRONAURA_STAGED_CONFIG": str(tmp_path / "staged.json"),
        "CHRONAURA_STATUS": str(tmp_path / "status.json"),
        "CHRONAURA_CONTROL": str(tmp_path / "control"),
        "CHRONAURA_LAB_WORKSPACE": str(tmp_path / "lab"),
        "CHRONAURA_COMPONENTS": str(tmp_path / "components"),
        "CHRONAURA_ENGINE_CONTROL_HELPER": str(tmp_path / "missing-helper"),
        "CHRONAURA_DEVELOPER_TOKEN": "api-test-token",
        "CHRONAURA_HARDWARE_TARGET": str(tmp_path / "hardware-target.json"),
        "CHRONAURA_SIGNING_KEY": keys["private_key"],
        "CHRONAURA_OFFICIAL_PUBLIC_KEY": keys["public_key"],
        "CHRONAURA_OFFICIAL_RELEASES": str(tmp_path / "official-releases"),
    })
    process = subprocess.Popen(
        [sys.executable, str(STUDIO / "server.py")],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(50):
            try:
                status, _ = _request(base, "/api/v1/health")
                if status == 200:
                    break
            except OSError:
                time.sleep(0.1)
        else:
            raise AssertionError("Studio API non avviata")

        package = _official_filter_package(tmp_path, keys)
        payload = {
            "filename": package.name,
            "data_base64": base64.b64encode(package.read_bytes()).decode("ascii"),
        }
        status, body = _request(base, "/api/v1/components/import-official", "POST", payload)
        imported = json.loads(body)
        assert status == 201, imported
        assert imported["runtime_eligible"] is False
        assert imported["component"]["source_trust"] == "official-signature-verified"
        assert imported["component"]["qualification_state"] == "needs-local-hardware-qualification"

        tampered = tmp_path / "tampered.chronaurapkg"
        _tamper_artifact(package, tampered)
        payload["filename"] = tampered.name
        payload["data_base64"] = base64.b64encode(tampered.read_bytes()).decode("ascii")
        status, body = _request(base, "/api/v1/components/import-official", "POST", payload)
        assert status == 400
        assert "hash" in json.loads(body)["error"].lower()
    finally:
        process.terminate()
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
