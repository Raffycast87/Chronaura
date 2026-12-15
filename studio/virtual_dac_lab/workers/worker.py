#!/usr/bin/env python3
"""Single-job offline worker. No ALSA, network, Engine IPC or live DSP linkage."""
from __future__ import annotations
import argparse
import os
import signal
import traceback
from pathlib import Path

from ..domain.store import load_json, atomic_json, ensure_layout
from ..domain.contracts import validate_job
from ..application.dispatcher import execute
from ..infrastructure.resource_policy import apply_worker_limits
from ..service import engine_is_active
from ..interlock import EngineLabLease, InterlockUnavailable


def stamp():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


_CANCELLED = False


def _request_cancel(_signum, _frame):
    global _CANCELLED
    _CANCELLED = True


def _checkpoint(jobdir: Path):
    if _CANCELLED or (jobdir / "cancel.requested").exists():
        raise InterruptedError("job annullato dall'operatore")


def main():
    signal.signal(signal.SIGTERM, _request_cancel)
    if hasattr(signal, "SIGINT"):
        signal.signal(signal.SIGINT, _request_cancel)

    parser = argparse.ArgumentParser()
    parser.add_argument("--job-dir", required=True)
    args = parser.parse_args()
    jobdir = Path(args.job_dir).resolve()
    root = jobdir.parent.parent.resolve()
    if (jobdir.parent != (root / "jobs").resolve() or len(jobdir.name) != 32
            or any(c not in "0123456789abcdef" for c in jobdir.name)):
        raise SystemExit("job directory non valido")

    ensure_layout(root)
    input_data = load_json(jobdir / "input.json", None)
    if not isinstance(input_data, dict):
        return 2
    status = load_json(jobdir / "status.json", {})
    lease = EngineLabLease()
    try:
        # systemd-state check is retained as a fail-closed guard for legacy or
        # non-cooperating engines; the shared OS lock closes the start-after-check race
        # for the ChronAura Engine built with the shared runtime interlock.
        if engine_is_active():
            raise InterlockUnavailable("Engine attivo o stato systemd non determinabile")
        lease.acquire()
        status.update(state="running", started_at=stamp(), updated_at=stamp(), pid=os.getpid())
        atomic_json(jobdir / "status.json", status)

        resource_report = apply_worker_limits()
        status["resource_policy"] = resource_report
        atomic_json(jobdir / "status.json", status)
        if engine_is_active():
            raise RuntimeError("Engine attivo o stato systemd non determinabile: job offline sospeso per proteggere il percorso real-time")

        _checkpoint(jobdir)
        kind = input_data["kind"]
        payload = validate_job(kind, input_data["payload"])
        project = Path(__file__).resolve().parents[3] / "dsp-evolution"
        reference = Path(__file__).resolve().parents[1] / "reference_library" / "aurora_1_1_3"
        result = execute(kind, payload, root, project, reference)
        _checkpoint(jobdir)
        if engine_is_active():
            raise RuntimeError("Engine avviato durante il job: lock esclusivo mantenuto; output offline isolato")

        status.update(state="completed", progress=100, result=result,
                      completed_at=stamp(), updated_at=stamp())
        atomic_json(jobdir / "status.json", status)
        atomic_json(jobdir / "result.json", result)
        return 0
    except InterlockUnavailable as exc:
        status.update(state="failed", error=str(exc), completed_at=stamp(), updated_at=stamp())
        atomic_json(jobdir / "status.json", status)
        return 75
    except InterruptedError as exc:
        status.update(state="cancelled", error=str(exc), completed_at=stamp(), updated_at=stamp())
        atomic_json(jobdir / "status.json", status)
        return 130
    except Exception as exc:
        if _CANCELLED:
            status.update(state="cancelled", error="job annullato durante un'operazione offline",
                          completed_at=stamp(), updated_at=stamp())
            atomic_json(jobdir / "status.json", status)
            return 130
        status.update(state="failed", error=str(exc), traceback=traceback.format_exc()[-6000:],
                      completed_at=stamp(), updated_at=stamp())
        atomic_json(jobdir / "status.json", status)
        return 1
    finally:
        lease.release()


if __name__ == "__main__":
    raise SystemExit(main())
