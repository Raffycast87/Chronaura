#!/usr/bin/env python3
"""Run a test command while publishing a read-only status report for Studio."""
from __future__ import annotations

import argparse
import queue
import subprocess
import sys
import threading
from pathlib import Path
from typing import TextIO

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "studio"))

from test_observer import (
    TestObserverError,
    finish_run,
    heartbeat_run,
    record_output_line,
    start_run,
)


def _read_output(stream: TextIO, lines: queue.Queue[str | None]) -> None:
    for line in stream:
        lines.put(line)
    lines.put(None)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test-id", required=True, help="ID presente in studio/test_observer_catalog.json")
    parser.add_argument("command", nargs=argparse.REMAINDER, help="Comando e argomenti dopo --")
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("specificare il comando da eseguire dopo --")

    try:
        report = start_run(args.test_id)
    except TestObserverError as exc:
        parser.error(str(exc))

    process: subprocess.Popen[str] | None = None
    try:
        process = subprocess.Popen(
            command,
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        if process.stdout is not None:
            lines: queue.Queue[str | None] = queue.Queue()
            reader = threading.Thread(target=_read_output, args=(process.stdout, lines), daemon=True)
            reader.start()
            while True:
                try:
                    line = lines.get(timeout=5)
                except queue.Empty:
                    heartbeat_run(report)
                    continue
                if line is None:
                    break
                sys.stdout.write(line)
                sys.stdout.flush()
                record_output_line(report, line)
            reader.join()
        exit_code = process.wait()
    except OSError:
        finish_run(report, None, launch_failed=True)
        print("Impossibile avviare il comando di test.", file=sys.stderr)
        return 127
    except KeyboardInterrupt:
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        finish_run(report, process.returncode if process is not None else None, interrupted=True)
        return 130
    finish_run(report, exit_code)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
