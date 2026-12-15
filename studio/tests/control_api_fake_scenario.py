#!/usr/bin/env python3
"""Black-box Studio -> sudo boundary -> fake Engine helper contract.

The fake sudo is injected through PATH, so the test cannot invoke host sudo,
systemd, the installed control broker, or real audio hardware.
"""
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

# Windows only: CreateProcess resolves "sudo" from C:\Windows\System32 before PATH,
# so a PATH shim cannot intercept it. This launcher runs server.py in-process and
# redirects any sudo/sudo.exe Popen call (bare or absolute path) to the fake sudo.
WINDOWS_SUDO_SHIM = (
    "import os, runpy, subprocess, sys\n"
    "fake_sudo, server = sys.argv[1], sys.argv[2]\n"
    "class _SudoShimPopen(subprocess.Popen):\n"
    "    def __init__(self, args, *a, **kw):\n"
    "        if isinstance(args, (list, tuple)) and args and os.path.basename(str(args[0])).lower() in ('sudo', 'sudo.exe'):\n"
    "            args = [sys.executable, fake_sudo, *args[1:]]\n"
    "        super().__init__(args, *a, **kw)\n"
    "subprocess.Popen = _SudoShimPopen\n"
    "sys.path.insert(0, os.path.dirname(server))\n"
    "sys.argv = [server]\n"
    "runpy.run_path(server, run_name='__main__')\n"
)


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def request(base: str, path: str, payload=None):
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(base + path, data=data, method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        return exc.code, json.loads(raw) if raw else {}


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="chronaura-fake-control-api-") as td:
        root = Path(td)
        bindir = root / "bin"
        bindir.mkdir()
        actions = root / "actions.log"
        helper = root / "fake-engine-control"
        helper.write_text(
            "#!/usr/bin/env python3\n"
            "import os, pathlib, sys\n"
            "pathlib.Path(os.environ['FAKE_ENGINE_ACTIONS']).open('a').write(sys.argv[1]+'\\n')\n"
            "failed = pathlib.Path(os.environ['FAKE_ENGINE_FAIL_FILE']).read_text().splitlines() if pathlib.Path(os.environ['FAKE_ENGINE_FAIL_FILE']).exists() else []\n"
            "sys.exit(7 if sys.argv[1] in failed else 0)\n",
            encoding="utf-8")
        helper.chmod(0o755)
        if os.name == "nt" or sys.platform == "win32":
            fake_sudo = root / "fake_sudo.py"
            fake_sudo.write_text(
                "import subprocess, sys\n"
                "args = sys.argv[1:]\n"
                "if args and args[0] == '-n':\n"
                "    args = args[1:]\n"
                "sys.exit(subprocess.call([sys.executable, *args]))\n", encoding="utf-8")
            server_cmd = [sys.executable, "-c", WINDOWS_SUDO_SHIM, str(fake_sudo), str(STUDIO / "server.py")]
        else:
            fake_sudo = bindir / "sudo"
            fake_sudo.write_text(
                "#!/bin/sh\n"
                "shift\n"
                "exec \"$@\"\n", encoding="utf-8")
            fake_sudo.chmod(0o755)
            server_cmd = [sys.executable, str(STUDIO / "server.py")]

        port = free_port()
        env = os.environ.copy()
        path_sep = os.pathsep
        env.update({
            "PATH": f"{bindir}{path_sep}{env.get('PATH', '')}",
            "FAKE_ENGINE_ACTIONS": str(actions),
            "FAKE_ENGINE_FAIL_FILE": str(root / "fail-actions.txt"),
            "CHRONAURA_STUDIO_HOST": "127.0.0.1",
            "CHRONAURA_STUDIO_PORT": str(port),
            "CHRONAURA_ENGINE_CONTROL_HELPER": str(helper),
            "CHRONAURA_CONFIG": str(root / "chronaura.conf"),
            "CHRONAURA_STATUS": str(root / "status.json"),
            "CHRONAURA_STAGED_CONFIG": str(root / "staged.json"),
            "CHRONAURA_SIMULATION_STATE": str(root / "simulation.json"),
            "CHRONAURA_CONTROL": str(root / "control"),
            "CHRONAURA_LAB_WORKSPACE": str(root / "lab"),
            "CHRONAURA_DEVELOPER_TOKEN": "fake-control-test-token",
        })
        (root / "chronaura.conf").write_text("path_mode = fir\noutput_mode = pcm\n", encoding="utf-8")
        staged = root / "staged.json"
        staged.write_text('{"fixture":"preserve-me"}\n', encoding="utf-8")
        staged_before = staged.read_bytes()
        proc = subprocess.Popen(server_cmd, cwd=STUDIO,
                                env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        base = f"http://127.0.0.1:{port}"
        try:
            for _ in range(80):
                if proc.poll() is not None:
                    out, err = proc.communicate(timeout=1)
                    raise AssertionError(f"Studio exited {proc.returncode}: {out}\n{err}")
                try:
                    with urllib.request.urlopen(base + "/api/v1/health", timeout=1) as response:
                        if response.status == 200:
                            break
                except Exception:
                    time.sleep(0.1)
            else:
                raise AssertionError("Studio health timeout")

            # These requests traverse the real HTTP handler and its helper dispatch.
            for endpoint, expected_action in (("/api/v1/config/apply", "apply-staged"),
                                              ("/api/v1/engine/stop", "stop"),
                                              ("/api/v1/cpu-scheduler/rollback", "rollback-cpu")):
                try:
                    code, body = request(base, endpoint, {})
                except Exception:
                    print("DEBUG proc", proc.poll(), "actions", actions.read_text() if actions.exists() else "missing")
                    raise
                assert code == 200 and body["ok"] is True, (endpoint, code, body)
                assert body["action"] == expected_action

            # An unqualified host must fail closed before start/restart reach even
            # the injected helper; the action log is the observable boundary.
            for endpoint in ("/api/v1/engine/start", "/api/v1/engine/restart"):
                code, blocked = request(base, endpoint, {})
                assert code == 409, (endpoint, code, blocked)
                assert blocked["safety"]["can_start"] is False, (endpoint, blocked)
            assert actions.read_text(encoding="utf-8").splitlines() == ["apply-staged", "stop", "rollback-cpu"]

            # A fake helper rejection is propagated as HTTP 409, never as success.
            (root / "fail-actions.txt").write_text("apply-staged\n", encoding="utf-8")
            code, rejected = request(base, "/api/v1/config/apply", {})
            assert code == 409 and rejected["ok"] is False
            assert rejected["action"] == "apply-staged"
            assert actions.read_text(encoding="utf-8").splitlines() == ["apply-staged", "stop", "rollback-cpu", "apply-staged"]
            assert staged.read_bytes() == staged_before

            # A missing helper is an explicit 503 and cannot dispatch an action.
            helper.rename(root / "fake-engine-helper-disabled")
            code, unavailable = request(base, "/api/v1/config/apply", {})
            assert code == 503 and unavailable["error"] == "helper root non installato", (code, unavailable)
            assert actions.read_text(encoding="utf-8").splitlines() == ["apply-staged", "stop", "rollback-cpu", "apply-staged"]
            print("PASS Studio HTTP fake boundary: apply/stop/rollback dispatch; safety, helper failure/missing and staged preservation")
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=2)
            if proc.stdout:
                proc.stdout.close()
            if proc.stderr:
                proc.stderr.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
