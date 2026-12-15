#!/usr/bin/env python3
"""Black-box smoke/regression tests for the isolated ChronAura Studio API."""
from __future__ import annotations
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT.parent / "dsp-evolution"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def request(base: str, path: str, method="GET", payload=None, extra_headers=None):
    data = None if payload is None else json.dumps(payload).encode()
    headers={"Content-Type": "application/json"}
    if extra_headers: headers.update(extra_headers)
    req = urllib.request.Request(base + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            raw = response.read()
            content_type = response.headers.get("Content-Type", "")
            return response.status, (json.loads(raw) if "json" in content_type else raw)
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        return exc.code, json.loads(raw) if raw else {}


def start_server(env: dict, port: int) -> subprocess.Popen:
    proc = subprocess.Popen([sys.executable, str(ROOT / "server.py")], cwd=ROOT, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    wait_health(f"http://127.0.0.1:{port}", proc)
    return proc


def stop_server(proc: subprocess.Popen):
    proc.terminate()
    try:
        proc.wait(timeout=4)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=2)


def wait_health(base: str, proc: subprocess.Popen):
    for _ in range(80):
        if proc.poll() is not None:
            raise RuntimeError(f"Studio exited early: {proc.returncode}")
        try:
            code, payload = request(base, "/api/v1/health")
            if code == 200 and payload.get("ok"):
                return
        except Exception:
            time.sleep(0.1)
    raise RuntimeError("Studio health timeout")


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="chronaura-studio-test-") as td:
        tmp = Path(td)
        config = tmp / "chronaura.conf"
        config.write_text(
            "audio_backend = alsa\npath_mode = fir\noutput_mode = pcm\n"
            "bits = 24\ndither = on\nfilter = x8_lin_1024.caf\n"
            "dsd_modulator = noiseloop-5\ncontrol_file = " + str(tmp / "control") + "\n",
            encoding="utf-8")
        status = tmp / "status.json"
        status.write_text(json.dumps({
            "engine": {"path_mode": "fir", "output_mode": "pcm"},
            "dsp": {"bits": 24, "filter": {"oversampling": 8}, "dither_enabled": True},
        }), encoding="utf-8")
        port = free_port()
        env = os.environ.copy()
        env.update({
            "CHRONAURA_STUDIO_HOST": "127.0.0.1", "CHRONAURA_STUDIO_PORT": str(port),
            "CHRONAURA_CONFIG": str(config), "CHRONAURA_STATUS": str(status),
            "CHRONAURA_STAGED_CONFIG": str(tmp / "staged.json"),
            "CHRONAURA_SIMULATION_STATE": str(tmp / "simulation.json"),
            "CHRONAURA_CONTROL": str(tmp / "control"), "CHRONAURA_SCOPE": str(tmp / "scope.json"),
            "CHRONAURA_TEST_OBSERVER_DIR": str(tmp / "test-observer"),
            "CHRONAURA_DEVELOPER_TOKEN": "test-owner-token",
            "CHRONAURA_HARDWARE_TARGET": str(tmp / "hardware-target.json"),
            "CHRONAURA_LAB_WORKSPACE": str(tmp / "lab-workspace"),
            "CHRONAURA_LAB_DEVELOPMENT_MODE": "1",
            "CHRONAURA_DSP_ENGINE_ACTIVE": "0",
        })
        proc = start_server(env, port)
        base = f"http://127.0.0.1:{port}"
        try:
            # Release gate: every asset referenced by the Studio shell must be served.
            for asset, mime in (
                ("/", "text/html"),
                ("/manifest.webmanifest?v=chronaura-ui-20261210-16", "application/manifest+json"),
                ("/icon.svg?v=chronaura-ui-20261210-16", "image/svg+xml"),
                ("/assets/css/studio.css?v=chronaura-ui-20261210-15", "text/css"),
                ("/assets/js/studio.js?v=chronaura-ui-20261210-15", "javascript"),
                ("/assets/js/physical_patchbay.js?v=chronaura-ui-20261210-15", "javascript"),
                ("/sw.js", "javascript"),
            ):
                code, body = request(base, asset)
                assert code == 200, (asset, code)
                if mime == "text/html":
                    assert b"physical_patchbay.js?v=chronaura-ui-20261210-15" in body
                elif mime == "text/css":
                    assert b":root" in body
                elif "manifest.webmanifest" in asset:
                    assert body.get("start_url") == "/"
                elif "icon.svg" in asset:
                    assert b"<svg" in body
                else:
                    assert len(body) > 100, asset
            code, dev = request(base, "/api/v1/developer/status")
            assert code == 200 and dev["developer_mode_available"] is True
            code, denied = request(base, "/api/v1/developer/hardware-target/capture", "POST", {"label":"test"})
            assert code == 403, (code, denied)
            code, target = request(base, "/api/v1/developer/hardware-target/capture", "POST", {"label":"test target"},
                                   {"X-ChronAura-Developer-Token":"test-owner-token"})
            assert code == 201 and target["hardware_target"]["fingerprint"]
            assert (tmp / "hardware-target.json").is_file()

            code, profiles = request(base, "/api/v1/profiles")
            assert code == 200
            assert profiles["noise_reduction"]["implemented"] is False
            assert profiles["noise_reduction"]["sandbox_prototype"] is True
            assert profiles["noise_reduction"]["runtime_eligible"] is False
            labels = {p["label"] for p in profiles["modulators"]["profiles"]}
            expected = {"NoiseLoop-5", "AccuMath", "Kinetic Chaos", "Cascade Matrix", "Velvet Analog"}
            assert expected <= labels, (expected - labels)

            code, config_view = request(base, "/api/v1/config")
            assert code == 200
            assert config_view["configured"]["bits"]["value"] == 24
            assert config_view["configured"]["pcm_container_bits"]["value"] == 32
            assert config_view["configured"]["dither"]["value"] is True
            assert config_view["configured"]["dither_mode"]["value"] == "tpdf"
            assert config_view["configured"]["eq_auto_headroom"]["value"] is True
            code, devices_view = request(base, "/api/v1/devices")
            assert code == 200 and devices_view["pcm_opened"] is False
            code, patchbay_view = request(base, "/api/v1/patchbay")
            assert code == 200, (code, patchbay_view)
            code, telemetry = request(base, "/api/v1/telemetry")
            assert code == 200
            assert "host_cpu_per_core" in telemetry and "engine_cpu_per_thread" in telemetry
            if os.name == "nt":
                assert telemetry["host_cpu_per_core"]["state"] == "not-supported"
                assert telemetry["engine_cpu_per_thread"]["state"] == "not-supported"

            code, staged = request(base, "/api/v1/config/staged", "PUT", {"bits": 32, "pcm_container_bits": 32, "dither": False, "path_mode": "direct"})
            assert code == 200 and staged["applied"] is False
            staged_disk = json.loads((tmp / "staged.json").read_text())
            assert staged_disk["bits"] == 32 and staged_disk["pcm_container_bits"] == 32
            # Persisted staged carries only canonical dither_mode (broker contract);
            # the legacy boolean is derived in API presentation, not stored.
            assert "dither" not in staged_disk and staged_disk["dither_mode"] == "off" and staged_disk["path_mode"] == "direct"

            # Restart boundary: staged changes must survive a complete Studio process
            # restart, remain visible to the GUI, and never rewrite the Engine config.
            stop_server(proc)
            proc = start_server(env, port)
            code, recovered_config = request(base, "/api/v1/config")
            assert code == 200, (code, recovered_config)
            recovered = recovered_config["staged"]
            assert recovered["bits"] == 32 and recovered["pcm_container_bits"] == 32
            assert recovered["path_mode"] == "direct" and recovered["dither"] is False
            assert "bits = 24" in config.read_text(encoding="utf-8")
            assert "path_mode = fir" in config.read_text(encoding="utf-8")

            code, ns2_staged = request(base, "/api/v1/config/staged", "PUT", {
                "path_mode": "direct", "output_mode": "pcm", "dither_mode": "tpdf_ns2", "eq_auto_headroom": False,
            })
            assert code == 200 and ns2_staged["staged"]["dither_mode"] == "tpdf_ns2"
            assert ns2_staged["staged"]["dither"] is True and ns2_staged["staged"]["eq_auto_headroom"] is False
            code, hp_staged = request(base, "/api/v1/config/staged", "PUT", {"dither_mode": "hp_tpdf_ns1"})
            assert code == 200 and hp_staged["staged"]["dither_mode"] == "hp_tpdf_ns1"
            code, ambiguous_dither = request(base, "/api/v1/config/staged", "PUT", {"dither": True, "dither_mode": "tpdf"})
            assert code == 400, (code, ambiguous_dither)
            code, invalid_dither = request(base, "/api/v1/config/staged", "PUT", {"dither_mode": "pink"})
            assert code == 400, (code, invalid_dither)
            code, advisor = request(base, "/api/v1/advisor")
            assert code == 200
            assert advisor["evaluation"]["configuration_source"] == "staged"
            assert advisor["evaluation"]["configuration_state"] == "staged-not-applied"
            assert advisor["configured_chain"]["path_mode"] == "direct"
            staged_disk["state"] = "applied"
            staged_disk["applied_at"] = "test-fixture-only"
            (tmp / "staged.json").write_text(json.dumps(staged_disk), encoding="utf-8")
            code, applied_advisor = request(base, "/api/v1/advisor")
            assert code == 200
            assert applied_advisor["evaluation"]["configuration_source"] == "applied"
            assert "non certifica" in applied_advisor["evaluation"]["note"]
            staged_path = tmp / "staged.json"
            staged_path.write_text("{invalid", encoding="utf-8")
            code, invalid_safety = request(base, "/api/v1/safety")
            assert code == 200 and invalid_safety["can_start"] is False
            assert invalid_safety["evaluation"]["configuration_state"] == "unavailable"
            staged_path.write_text(json.dumps(staged_disk), encoding="utf-8")

            code, valid_16 = request(base, "/api/v1/config/staged", "PUT", {
                "path_mode": "fir", "output_mode": "pcm", "bits": 16, "pcm_container_bits": 24,
            })
            assert code == 200, (code, valid_16)
            assert valid_16["staged"]["bits"] == 16 and valid_16["staged"]["pcm_container_bits"] == 24
            code, bad_pair = request(base, "/api/v1/config/staged", "PUT", {
                "bits": 24, "pcm_container_bits": 16,
            })
            assert code == 400, (code, bad_pair)
            staged_after_rejection = json.loads((tmp / "staged.json").read_text())
            assert staged_after_rejection["bits"] == 16
            assert staged_after_rejection["pcm_container_bits"] == 24

            code, cpu_staged = request(base, "/api/v1/config/staged", "PUT", {
                "cpu_capture": "auto", "cpu_dsp": -1, "cpu_control": "auto",
                "rt_capture": 65, "rt_dsp": 70,
            })
            assert code == 200 and cpu_staged["applied"] is False
            assert cpu_staged["staged"]["cpu_capture"] == "auto"
            assert cpu_staged["staged"]["cpu_dsp"] == -1
            assert cpu_staged["staged"]["rt_capture"] == 65
            code, cpu_validation = request(base, "/api/v1/cpu-scheduler/validate", "POST", {})
            assert code == 200 and cpu_validation["valid"] is True
            assert cpu_validation["applicable"] is True
            assert cpu_validation["priority_permission_check"] == "Engine startup"
            code, manual_unverified = request(base, "/api/v1/cpu-scheduler/validate", "POST", {"cpu_capture": 1})
            assert code == 200 and manual_unverified["valid"] is True
            assert manual_unverified["applicable"] is False
            code, stage_manual = request(base, "/api/v1/config/staged", "PUT", {"cpu_capture": 1})
            assert code == 200, (code, stage_manual)
            code, apply_blocked = request(base, "/api/v1/cpu-scheduler/apply", "POST", {})
            assert code == 409 and "non applicabile" in apply_blocked["error"]
            code, restore_auto = request(base, "/api/v1/config/staged", "PUT", {"cpu_capture": "auto"})
            assert code == 200, (code, restore_auto)
            code, bad_cpu = request(base, "/api/v1/config/staged", "PUT", {"cpu_capture": -2})
            assert code == 400, (code, bad_cpu)
            code, bad_priority = request(base, "/api/v1/config/staged", "PUT", {"rt_dsp": 100})
            assert code == 400, (code, bad_priority)
            status.write_text(json.dumps({
                "startup": {"thread_placement": {"topology": {
                    "allowed_state": "verified", "topology_state": "verified",
                    "allowed_logical_cpus": [2, 4],
                }}},
            }), encoding="utf-8")
            code, rejected_cpu = request(base, "/api/v1/cpu-scheduler/validate", "POST", {"cpu_capture": 3})
            assert code == 200 and rejected_cpu["valid"] is False
            assert any("non consentita" in error for error in rejected_cpu["errors"])
            code, valid_manual_cpu = request(base, "/api/v1/cpu-scheduler/validate", "POST", {"cpu_capture": 2})
            assert code == 200 and valid_manual_cpu["valid"] is True
            assert valid_manual_cpu["applicable"] is True
            status.write_text(json.dumps({
                "engine": {"path_mode": "fir", "output_mode": "pcm"},
                "dsp": {"bits": 24, "filter": {"oversampling": 8}, "dither_enabled": True},
            }), encoding="utf-8")

            code, live = request(base, "/api/v1/control", "POST", {"cmd": "dither", "value": "off"})
            assert code == 202, (code, live)
            ctl = (tmp / "control").read_text()
            assert "cmd=dither" in ctl and "value=off" in ctl
            code, live_ns2 = request(base, "/api/v1/control", "POST", {"cmd": "dither", "value": "tpdf_ns2"})
            assert code == 202 and live_ns2["value"] == "tpdf_ns2"
            code, live_hp = request(base, "/api/v1/control", "POST", {"cmd": "dither", "value": "hp_tpdf_ns2"})
            assert code == 202 and live_hp["value"] == "hp_tpdf_ns2"
            code, live_auto = request(base, "/api/v1/control", "POST", {"cmd": "eq_auto", "value": "off"})
            assert code == 202 and live_auto["cmd"] == "eq_auto"
            ctl = (tmp / "control").read_text()
            assert "cmd=eq_auto" in ctl and "value=off" in ctl
            for live_bits in (16, 32):
                status.write_text(json.dumps({
                    "engine": {"path_mode": "fir", "output_mode": "pcm"},
                    "dsp": {"bits": live_bits, "filter": {"oversampling": 8}, "dither_enabled": True},
                }), encoding="utf-8")
                code, live_any_precision = request(base, "/api/v1/control", "POST", {"cmd": "dither", "value": "on"})
                assert code == 202, (live_bits, code, live_any_precision)
            status.write_text(json.dumps({
                "engine": {"path_mode": "fir", "output_mode": "pcm"},
                "dsp": {"bits": 24, "filter": {"oversampling": 8}, "dither_enabled": True},
            }), encoding="utf-8")

            code, live_eq = request(base, "/api/v1/control", "POST", {"cmd": "eq", "value": "on"})
            assert code == 202, (code, live_eq)
            ctl = (tmp / "control").read_text()
            assert "cmd=eq" in ctl and "value=on" in ctl
            code, live_gain = request(base, "/api/v1/control", "POST", {"cmd": "gain_db", "value": -7.25})
            assert code == 202, (code, live_gain)

            code, rejected = request(base, "/api/v1/control", "POST", {"cmd": "filter", "value": "x16_lin_2048.caf"})
            assert code == 409, (code, rejected)

            code, accepted = request(base, "/api/v1/control", "POST", {"cmd": "filter", "value": "x8_min_1024.caf"})
            assert code == 202, (code, accepted)

            status.write_text(json.dumps({"engine": {"path_mode": "direct", "output_mode": "pcm"},
                                          "dsp": {"bits": 16, "filter": {"oversampling": 1}, "dither_enabled": False}}), encoding="utf-8")
            code, direct_dither = request(base, "/api/v1/control", "POST", {"cmd": "dither", "value": "on"})
            assert code == 409, (code, direct_dither)

            code, html = request(base, "/")
            assert code == 200 and b"Virtual DAC Lab" in html
            code, observer = request(base, "/api/v1/test-observer")
            assert code == 200 and observer["schema"] == "chronaura-test-observer/1"
            assert any(row["id"] == "vm42-audio-qualification" for row in observer["catalog"])
            assert b"Test &amp; Qualifica" in html

            # AudioLab integration gate: every data feed used by the Virtual DAC Lab
            # must be reachable and isolated in this test's temporary workspace.
            code, lab_health = request(base, "/api/v1/virtual-dac-lab/health")
            assert code == 200 and lab_health["ok"] is True
            assert lab_health["worker_process_separate"] is True
            assert lab_health["engine_connection"] is False
            assert Path(lab_health["workspace"]).resolve() == (tmp / "lab-workspace").resolve()
            code, lab_jobs = request(base, "/api/v1/virtual-dac-lab/jobs")
            assert code == 200 and lab_jobs["jobs"] == [] and lab_jobs["active_count"] == 0
            code, lab_candidates = request(base, "/api/v1/virtual-dac-lab/candidates")
            assert code == 200 and {"filters", "eq", "modulators", "e30", "reference_curves"} <= set(lab_candidates)
            code, lab_sources = request(base, "/api/v1/virtual-dac-lab/sources")
            assert code == 200 and lab_sources == {"registered": [], "inbox": []}
            code, sandbox = request(base, "/api/v1/simulation", "PUT", {"enabled": True, "reset": True})
            assert code == 200 and sandbox["real_config_untouched"] is True
            code, virtual_advisor = request(base, "/api/v1/advisor")
            assert code == 200
            assert virtual_advisor["evaluation"]["configuration_source"] == "simulation"
            assert virtual_advisor["evaluation"]["configuration_state"] == "simulated"
            assert virtual_advisor["evaluation"]["runtime_status_file_loaded"] is False
            assert virtual_advisor["configured_chain"]["path_mode"] == "fir"
            code, virtual_safety = request(base, "/api/v1/safety")
            assert code == 200 and virtual_safety["evaluation"]["configuration_source"] == "simulation"
            print("PASS Studio API: preflight provenance; sandbox isolation; PCM validation; live controls; AudioLab health/jobs/candidates/sources; static assets served")
            return 0
        finally:
            stop_server(proc)


if __name__ == "__main__":
    raise SystemExit(main())
