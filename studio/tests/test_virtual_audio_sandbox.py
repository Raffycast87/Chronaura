#!/usr/bin/env python3
"""Black-box tests for Studio's isolated virtual audio sandbox."""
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

STUDIO = Path(__file__).resolve().parents[1]


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def request(base: str, path: str, method: str = "GET", payload=None):
    raw = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(base + path, data=raw, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as exc:
        body = exc.read()
        return exc.code, json.loads(body) if body else {}


def start_server(tmp: Path, port: int):
    env = os.environ.copy()
    env.update({
        "CHRONAURA_STUDIO_HOST": "127.0.0.1",
        "CHRONAURA_STUDIO_PORT": str(port),
        "CHRONAURA_CONFIG": str(tmp / "chronaura.conf"),
        "CHRONAURA_STATUS": str(tmp / "runtime-status.json"),
        "CHRONAURA_STAGED_CONFIG": str(tmp / "real-staged.json"),
        "CHRONAURA_SIMULATION_STATE": str(tmp / "studio-simulation.json"),
        "CHRONAURA_PATCHBAY_STATE": str(tmp / "patchbay-staged.json"),
        "CHRONAURA_PATCHBAY_RUNTIME_STATE": str(tmp / "patchbay-virtual-runtime.json"),
        "CHRONAURA_CONTROL": str(tmp / "real-control"),
        "CHRONAURA_SCOPE": str(tmp / "scope.json"),
        "CHRONAURA_LAB_WORKSPACE": str(tmp / "lab-workspace"),
        "CHRONAURA_PHASE5_STATE": str(tmp / "phase5-campaign-state.json"),
        "CHRONAURA_DEVELOPER_TOKEN": "sandbox-test-token",
    })
    proc = subprocess.Popen([sys.executable, str(STUDIO / "server.py")], cwd=STUDIO,
                            env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    base = f"http://127.0.0.1:{port}"
    for _ in range(80):
        if proc.poll() is not None:
            stdout, stderr = proc.communicate(timeout=1)
            raise RuntimeError(f"Studio exited: {proc.returncode}\n{stdout}\n{stderr}")
        try:
            code, payload = request(base, "/api/v1/health")
            if code == 200 and payload.get("ok"):
                return proc, base
        except Exception:
            time.sleep(0.1)
    proc.terminate()
    raise RuntimeError("Studio health timeout")


def stop_server(proc: subprocess.Popen):
    proc.terminate()
    try:
        _, stderr = proc.communicate(timeout=4)
    except subprocess.TimeoutExpired:
        proc.kill()
        _, stderr = proc.communicate(timeout=2)
    if stderr:
        print(f"Studio server stderr:\n{stderr}")


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="chronaura-sandbox-test-") as td:
        tmp = Path(td)
        (tmp / "chronaura.conf").write_text(
            "audio_backend = alsa\npath_mode = fir\noutput_mode = pcm\n"
            "bits = 24\ndither = on\nfilter = x8_lin_1024.caf\n"
            "dsd_modulator = ca.ref.05\n", encoding="utf-8")
        (tmp / "runtime-status.json").write_text(
            json.dumps({"engine": {"path_mode": "fir", "output_mode": "pcm"},
                        "dsp": {"bits": 24, "dither_enabled": True}}), encoding="utf-8")
        real_staged = {"real_marker": "must-remain-unchanged", "gain_db": -3.0}
        (tmp / "real-staged.json").write_text(json.dumps(real_staged), encoding="utf-8")

        port = free_port()
        proc, base = start_server(tmp, port)
        try:
            # GUI served by the actual Studio HTTP process exposes stage/apply/stop controls.
            req = urllib.request.Request(base + "/")
            with urllib.request.urlopen(req, timeout=5) as response:
                html = response.read().decode("utf-8")
            assert 'id="patchbay-save"' in html and 'id="patchbay-apply"' in html and 'id="patchbay-stop"' in html
            assert 'id="phase5-run"' in html and 'id="phase5-report-list"' in html
            code, phase5 = request(base, "/api/v1/phase5")
            assert code == 200 and phase5["schema"] == "chronaura-phase5-studio/1"
            assert phase5["sandbox_only"] is True and phase5["native_engine_touched"] is False
            assert phase5["cpp_summary"]["rows"] >= 200
            assert next(x for x in phase5["reports"] if x["id"] == "headroom")["status"] == "NOT_QUALIFIED"
            code, phase5_bad_payload = request(base, "/api/v1/phase5/run", "POST", {"run_native": True})
            assert code == 400
            code, phase5_blocked = request(base, "/api/v1/phase5/run", "POST", {})
            assert code == 409 and phase5_blocked["engine_untouched"] is True
            code, state = request(base, "/api/v1/simulation")
            assert code == 200 and state["enabled"] is False
            code, rejected_native = request(base, "/api/v1/config/staged", "PUT", {"path_mode": "pcm_direct"})
            assert code == 409 and "backend Engine nativo" in rejected_native["error"]

            code, enabled = request(base, "/api/v1/simulation", "PUT", {"enabled": True})
            assert code == 200 and enabled["simulation"]["enabled"] is True
            assert enabled["real_config_untouched"] is True and enabled["engine_actions_blocked"] is True
            code, sandbox_telemetry = request(base, "/api/v1/telemetry")
            assert code == 200
            assert sandbox_telemetry["host_cpu_per_core"]["state"] == "not-measured"
            assert sandbox_telemetry["engine_cpu_per_thread"]["state"] == "not-measured"
            code, cpu_staged_rejected = request(base, "/api/v1/config/staged", "PUT", {"cpu_capture": 0})
            assert code == 409 and cpu_staged_rejected["simulation"] is True
            code, cpu_validation_rejected = request(base, "/api/v1/cpu-scheduler/validate", "POST", {})
            assert code == 409 and cpu_validation_rejected["simulation"] is True

            code, inventory = request(base, "/api/v1/devices")
            assert code == 200 and inventory["simulation"] is True
            assert inventory["pcm_opened"] is False and inventory["capabilities_verified"] is False
            eps = {ep["id"]: ep for card in inventory["cards"] for ep in card["endpoints"]}
            assert len(eps) == 7 and all(ep["selectable"] is True for ep in eps.values())
            assert "sim:input:usb-capture" in eps and "sim:output:generic-usb-dac" in eps

            # Patchbay: stage -> validate -> apply -> stop entirely inside the virtual runtime.
            code, pb = request(base, "/api/v1/patchbay")
            assert code == 200 and pb["simulation"] is True and pb["validation"]["valid"] is True
            assert pb["apply_supported"] is True and pb["native_apply_supported"] is False
            code, applied = request(base, "/api/v1/patchbay/apply", "POST", {})
            assert code == 200 and applied["runtime"]["active"] is True
            assert applied["native_engine_touched"] is False
            code, pb_active = request(base, "/api/v1/patchbay")
            assert code == 200 and pb_active["runtime"]["active"] is True
            code, stopped = request(base, "/api/v1/patchbay/stop", "POST", {})
            assert code == 200 and stopped["runtime"]["active"] is False

            # Partial endpoint writes must merge, not overwrite each other.
            code, _ = request(base, "/api/v1/config/staged", "PUT", {"capture_endpoint": "sim:input:usb-capture"})
            assert code == 200
            code, _ = request(base, "/api/v1/config/staged", "PUT", {"playback_endpoint": "sim:output:generic-usb-dac"})
            assert code == 200

            # Simulated PCM Direct keeps S/PDIF valid bits distinct from the
            # PCM container exposed by the capture driver and never claims a
            # stream was opened.
            for rate in (44100, 48000, 96000):
                for bits in (16, 24, 32):
                    code, direct = request(base, "/api/v1/config/staged", "PUT", {
                        "path_mode": "pcm_direct", "output_mode": "pcm",
                        "capture_endpoint": "sim:input:usb-capture",
                        "playback_endpoint": "sim:output:generic-usb-dac",
                        "capture_rate": rate, "pcm_direct_bits": bits,
                    })
                    assert code == 200, direct
                    code, config = request(base, "/api/v1/config")
                    report = config["pcm_direct"]
                    assert report["simulation"] is True
                    assert report["match_status"] == "simulated-match"
                    assert report["spdif_received"]["rate_hz"] == rate
                    assert report["spdif_received"]["valid_bits"] == bits
                    assert report["input_pcm"]["format"] == "S32_LE"
                    assert report["requested_output"] == {
                        "rate_hz": rate, "format": "S32_LE",
                        "container_bits": 32, "valid_bits": bits, "channels": 2,
                    }
                    assert report["effective_output"]["state"] == "simulato · non aperto"

            code, unsupported = request(base, "/api/v1/config/staged", "PUT", {
                "path_mode": "pcm_direct", "capture_rate": 192000, "pcm_direct_bits": 24,
            })
            assert code == 200
            code, config = request(base, "/api/v1/config")
            assert config["pcm_direct"]["match_status"] == "simulated-incompatible"
            assert config["pcm_direct"]["effective_output"] is None

            code, tpdf_pcm = request(base, "/api/v1/config/staged", "PUT", {
                "path_mode": "fir", "output_mode": "pcm", "bits": 16,
                "pcm_container_bits": 24, "dither": True,
            })
            assert code == 200 and tpdf_pcm["simulation"] is True
            code, tpdf_config = request(base, "/api/v1/config")
            assert tpdf_config["configured"]["pcm_container_bits"]["value"] == 24
            assert tpdf_config["staged"]["bits"] == 16

            # Direct PCM and FIR/DSD256 are both editable and persisted as distinct combinations.
            code, direct = request(base, "/api/v1/config/staged", "PUT", {
                "path_mode": "direct", "output_mode": "pcm", "direct_eq": "off",
                "direct_asrc": False, "direct_clock_monitor": True, "capture_rate": 48000,
            })
            assert code == 200 and direct["simulation"] is True
            code, fir_dsd = request(base, "/api/v1/config/staged", "PUT", {
                "path_mode": "fir", "output_mode": "dsd256", "filter": "x8_lin_1024.caf",
                "dsd_modulator": "ca.temporal.07", "eq": "off", "gain_db": -8.5,
                "bits": 24, "pcm_container_bits": 32, "dither": True, "drift": False,
            })
            assert code == 200, fir_dsd

            code, config = request(base, "/api/v1/config")
            assert code == 200 and config["simulation"] is True
            staged = config["staged"]
            assert staged["capture_match"] == "SIM-USB-CAPTURE"
            assert staged["playback_match"] == "SIM-USB-DAC"
            assert staged["path_mode"] == "fir" and staged["output_mode"] == "dsd256"
            assert staged["pcm_container_bits"] == 32
            assert staged["dsd_modulator"] == "ca.temporal.07" and staged["gain_db"] == -8.5

            # The dedicated simulated Engine transport is available only through
            # its separate namespace; it never unlocks the native Engine routes.
            code, sim_started = request(base, "/api/v1/simulation/engine/start", "POST", {})
            assert code == 200 and sim_started["session"]["engine"] == "running"
            code, route_applied = request(base, "/api/v1/patchbay/apply", "POST", {})
            assert code == 200
            code, sim_routed = request(base, "/api/v1/simulation/engine/route", "POST", {"apply": True})
            assert code == 200 and sim_routed["session"]["routing"]["active"] is True
            code, sim_stopped = request(base, "/api/v1/simulation/engine/stop", "POST", {})
            assert code == 200 and sim_stopped["session"]["engine"] == "stopped"
            code, sim_restarted = request(base, "/api/v1/simulation/engine/restart", "POST", {})
            assert code == 200 and sim_restarted["session"]["engine"] == "running"
            code, sim_status = request(base, "/api/v1/simulation/engine")
            assert code == 200 and sim_status["native_engine_touched"] is False
            code, _ = request(base, "/api/v1/patchbay/stop", "POST", {})
            assert code == 200
            code, route_cleared = request(base, "/api/v1/simulation/engine")
            assert code == 200 and route_cleared["routing"]["active"] is False

            # Simulation must fail closed for every live Engine mutation channel.
            for path, payload in [
                ("/api/v1/engine/start", {}),
                ("/api/v1/engine/stop", {}),
                ("/api/v1/config/apply", {}),
                ("/api/v1/cpu-scheduler/apply", {}),
                ("/api/v1/cpu-scheduler/rollback", {}),
                ("/api/v1/control", {"cmd": "gain_db", "value": -4.0}),
                ("/api/v1/analyzer/mode", {"mode": "scope"}),
            ]:
                code, result = request(base, path, "POST", payload)
                assert code == 409 and result.get("engine_untouched") is True, (path, code, result)
            assert not (tmp / "real-control").exists()
            assert json.loads((tmp / "real-staged.json").read_text()) == real_staged
            # A final virtual apply is cleared automatically when Sandbox is disabled.
            code, _ = request(base, "/api/v1/patchbay/apply", "POST", {})
            assert code == 200
            code, disabled = request(base, "/api/v1/simulation", "PUT", {"enabled": False})
            assert code == 200
            code, sim_disabled = request(base, "/api/v1/simulation/engine")
            assert code == 200 and sim_disabled["engine"] == "stopped"
            code, pb_disabled = request(base, "/api/v1/patchbay")
            assert code == 200 and pb_disabled["runtime"]["active"] is False
            print("PASS virtual sandbox API: endpoint discovery, Patchbay stage/apply/stop, simulation-only graph state, Direct/FIR/DSD config persistence, live Engine mutations blocked, real staged config untouched")
        finally:
            stop_server(proc)

        # Restart Studio against the same sandbox file: state must survive process restart.
        # Re-enable simulation in its persisted state for the restart-persistence assertion.
        state_file = tmp / "studio-simulation.json"
        sim_state = json.loads(state_file.read_text(encoding="utf-8"))
        sim_state["enabled"] = True
        state_file.write_text(json.dumps(sim_state), encoding="utf-8")
        proc2, base2 = start_server(tmp, free_port())
        try:
            code, state2 = request(base2, "/api/v1/simulation")
            assert code == 200 and state2["enabled"] is True
            code, config2 = request(base2, "/api/v1/config")
            assert code == 200 and config2["staged"]["playback_match"] == "SIM-USB-DAC"
            assert config2["staged"]["output_mode"] == "dsd256"
            print("PASS virtual sandbox persistence across Studio process restart")
        finally:
            stop_server(proc2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
