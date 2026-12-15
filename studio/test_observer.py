"""Read-only test run reporting for the Studio Test & Qualification page."""
from __future__ import annotations

import json
import os
import platform
import re
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, TypeGuard, cast

from platform_paths import user_data_dir

CATALOG_PATH = Path(__file__).with_name("test_observer_catalog.json")
MAX_REPORT_BYTES = 256 * 1024
MAX_RECENT_RUNS = 100
RUN_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,95}$")
UNITTEST_CASE_PATTERN = re.compile(
    r"^\s*(?P<case>[A-Za-z0-9_]+)(?:\s+\((?P<owner>[A-Za-z0-9_.-]{1,120})\))?"
    r"\s+\.\.\.\s+(?P<result>ok|FAIL|ERROR|skipped(?:\s+.*)?)\s*$"
)
UNITTEST_TOTAL_PATTERN = re.compile(r"^Ran (?P<total>\d+) tests? in ")
PHASE_PATTERN = re.compile(r"^== (?P<phase>[^=]{1,120}) ==$")
ALLOWED_CASE_STATES = {"PASS", "FAIL", "ERROR", "SKIPPED"}


class TestObserverError(ValueError):
    """Raised when the test catalog or a requested test identity is invalid."""

    __test__ = False  # Pytest must not treat this exception type as a test class.


def _is_json_object(value: Any) -> TypeGuard[dict[str, Any]]:
    if not isinstance(value, dict):
        return False
    object_value = cast(dict[object, Any], value)
    return all(isinstance(key, str) for key in object_value)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _data_dir() -> Path:
    configured = os.environ.get("CHRONAURA_TEST_OBSERVER_DIR")
    return Path(configured).expanduser() if configured else user_data_dir() / "test-observer"


def _atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def _catalog_document() -> dict[str, Any]:
    try:
        raw = CATALOG_PATH.read_bytes()
    except OSError as exc:
        raise TestObserverError("Catalogo test non disponibile.") from exc
    if len(raw) > MAX_REPORT_BYTES:
        raise TestObserverError("Catalogo test oltre il limite consentito.")
    try:
        document = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise TestObserverError("Catalogo test non valido.") from exc
    if not _is_json_object(document) or document.get("schema") != "chronaura-test-catalog/1":
        raise TestObserverError("Catalogo test non valido.")
    raw_rows = document.get("tests")
    if not isinstance(raw_rows, list):
        raise TestObserverError("Catalogo test privo di una lista valida.")
    ids: set[str] = set()
    rows: list[dict[str, Any]] = []
    for row in cast(list[Any], raw_rows):
        if not _is_json_object(row):
            raise TestObserverError("Voce del catalogo test non valida.")
        test_id = row.get("id")
        if not isinstance(test_id, str) or not RUN_ID_PATTERN.fullmatch(test_id) or test_id in ids:
            raise TestObserverError("Identificativo test non valido o duplicato nel catalogo.")
        if not isinstance(row.get("name"), str) or not isinstance(row.get("reported_status"), str):
            raise TestObserverError("Voce del catalogo test incompleta.")
        ids.add(test_id)
        rows.append(row)
    document["tests"] = rows
    return document


def _catalog() -> list[dict[str, Any]]:
    return _catalog_document()["tests"]


def start_run(test_id: str) -> dict[str, Any]:
    """Persist a RUNNING record for a catalogued test before its process starts."""
    catalog_row = next((row for row in _catalog() if row["id"] == test_id), None)
    if catalog_row is None:
        raise TestObserverError("Test non presente nel catalogo.")
    now = _utc_now()
    run_id = f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{os.getpid()}-{uuid.uuid4().hex[:8]}"
    report: dict[str, Any] = {
        "schema": "chronaura-test-run/1",
        "run_id": run_id,
        "test_id": test_id,
        "name": catalog_row["name"],
        "area": catalog_row.get("area", ""),
        "stage": catalog_row.get("stage", ""),
        "state": "RUNNING",
        "started_at": now,
        "updated_at": now,
        "finished_at": None,
        "exit_code": None,
        "host_platform": platform.system(),
        "progress": {
            "completed": 0,
            "passed_total": 0,
            "failed_total": 0,
            "skipped_total": 0,
            "current_phase": None,
            "phase_completed": 0,
            "phase_total": None,
            "phase_passed": 0,
            "phase_failed": 0,
            "phase_skipped": 0,
            "current_case": None,
            "current_case_state": None,
        },
        "summary": None,
    }
    _atomic_json(_data_dir() / "runs" / f"{run_id}.json", report)
    return report


def record_output_line(report: dict[str, Any], line: str) -> bool:
    """Persist only parsed test-case metadata, never raw command output."""
    changed = False
    progress = report["progress"]
    phase_match = PHASE_PATTERN.match(line.strip())
    if phase_match:
        progress["current_phase"] = phase_match.group("phase").strip()
        progress["phase_completed"] = 0
        progress["phase_total"] = None
        progress["phase_passed"] = 0
        progress["phase_failed"] = 0
        progress["phase_skipped"] = 0
        progress["current_case"] = None
        progress["current_case_state"] = None
        changed = True
    match = UNITTEST_CASE_PATTERN.match(line.rstrip("\r\n"))
    if match:
        result = match.group("result")
        if result.startswith("skipped"):
            result = "SKIPPED"
        elif result == "ok":
            result = "PASS"
        progress["completed"] += 1
        progress["phase_completed"] += 1
        progress["passed_total"] += result == "PASS"
        progress["failed_total"] += result in {"FAIL", "ERROR"}
        progress["skipped_total"] += result == "SKIPPED"
        progress["phase_passed"] += result == "PASS"
        progress["phase_failed"] += result in {"FAIL", "ERROR"}
        progress["phase_skipped"] += result == "SKIPPED"
        progress["current_case"] = match.group("case")
        progress["current_case_state"] = result if result in ALLOWED_CASE_STATES else None
        changed = True
    total_match = UNITTEST_TOTAL_PATTERN.match(line.strip())
    if total_match:
        progress["phase_total"] = int(total_match.group("total"))
        changed = True
    if changed:
        report["updated_at"] = _utc_now()
        _atomic_json(_data_dir() / "runs" / f"{report['run_id']}.json", report)
    return changed


def heartbeat_run(report: dict[str, Any]) -> None:
    report["updated_at"] = _utc_now()
    _atomic_json(_data_dir() / "runs" / f"{report['run_id']}.json", report)


def finish_run(
    report: dict[str, Any],
    exit_code: int | None,
    interrupted: bool = False,
    launch_failed: bool = False,
) -> None:
    report["state"] = (
        "INTERRUPTED" if interrupted else "BLOCKED" if launch_failed else "PASS" if exit_code == 0 else "FAIL"
    )
    report["exit_code"] = exit_code
    report["finished_at"] = _utc_now()
    report["updated_at"] = report["finished_at"]
    if launch_failed:
        report["summary"] = "Processo test non avviato."
    elif interrupted:
        report["summary"] = "Esecuzione interrotta prima del completamento."
    elif report["state"] == "PASS":
        progress = report["progress"]
        report["summary"] = (
            f"{progress['passed_total']} superati, {progress['failed_total']} falliti, "
            f"{progress['skipped_total']} saltati"
            if progress["completed"]
            else "Processo terminato con exit code 0."
        )
    else:
        report["summary"] = f"Processo terminato con exit code {exit_code}."
    _atomic_json(_data_dir() / "runs" / f"{report['run_id']}.json", report)


def _validated_run(path: Path) -> dict[str, Any]:
    try:
        if path.stat().st_size > MAX_REPORT_BYTES:
            raise ValueError("report troppo grande")
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        raise TestObserverError("Report di esecuzione non leggibile.") from exc
    if not _is_json_object(report) or report.get("schema") != "chronaura-test-run/1":
        raise TestObserverError("Report di esecuzione non valido.")
    run_id = report.get("run_id")
    state = report.get("state")
    if (
        not isinstance(run_id, str)
        or not RUN_ID_PATTERN.fullmatch(run_id)
        or not isinstance(state, str)
        or state not in {"RUNNING", "PASS", "FAIL", "BLOCKED", "INTERRUPTED", "STALE"}
        or not _is_json_object(report.get("progress"))
    ):
        raise TestObserverError("Report di esecuzione non valido.")
    progress = report["progress"]
    def safe_count(value: Any) -> int:
        return min(10_000_000, max(0, value)) if isinstance(value, int) and not isinstance(value, bool) else 0

    return {
        "run_id": run_id,
        "test_id": str(report.get("test_id", ""))[:96],
        "name": str(report.get("name", ""))[:160],
        "area": str(report.get("area", ""))[:120],
        "stage": str(report.get("stage", ""))[:80],
        "state": state,
        "started_at": str(report.get("started_at", ""))[:40],
        "updated_at": str(report.get("updated_at", ""))[:40],
        "finished_at": str(report.get("finished_at") or "")[:40] or None,
        "exit_code": report.get("exit_code") if isinstance(report.get("exit_code"), int) else None,
        "host_platform": str(report.get("host_platform", ""))[:100],
        "progress": {
            "completed": safe_count(progress.get("completed", 0)),
            "passed_total": safe_count(progress.get("passed_total", 0)),
            "failed_total": safe_count(progress.get("failed_total", 0)),
            "skipped_total": safe_count(progress.get("skipped_total", 0)),
            "current_phase": str(progress.get("current_phase") or "")[:120] or None,
            "phase_completed": safe_count(progress.get("phase_completed", 0)),
            "phase_total": safe_count(progress["phase_total"]) if isinstance(progress.get("phase_total"), int) else None,
            "phase_passed": safe_count(progress.get("phase_passed", 0)),
            "phase_failed": safe_count(progress.get("phase_failed", 0)),
            "phase_skipped": safe_count(progress.get("phase_skipped", 0)),
            "current_case": str(progress.get("current_case") or "")[:120] or None,
            "current_case_state": (
                progress.get("current_case_state")
                if isinstance(progress.get("current_case_state"), str)
                and progress.get("current_case_state") in ALLOWED_CASE_STATES
                else None
            ),
        },
        "summary": str(report.get("summary") or "")[:240] or None,
    }


def _mark_stale(run: dict[str, Any]) -> dict[str, Any]:
    if run["state"] != "RUNNING":
        return run
    try:
        updated = datetime.fromisoformat(run["updated_at"].replace("Z", "+00:00"))
    except ValueError:
        run["state"] = "STALE"
        run["summary"] = "Timestamp non valido; stato da verificare."
        return run
    if updated.tzinfo is None:
        run["state"] = "STALE"
        run["summary"] = "Timestamp privo di timezone; stato da verificare."
        return run
    if datetime.now(timezone.utc) - updated > timedelta(seconds=30):
        run["state"] = "STALE"
        run["summary"] = "Nessun aggiornamento recente; esito da verificare."
    return run


def observer_snapshot() -> dict[str, Any]:
    """Return sanitized catalog/evidence and recent tracked runs for the read-only UI."""
    catalog_document = _catalog_document()
    catalog = catalog_document["tests"]
    runs_dir = _data_dir() / "runs"
    paths = []
    if runs_dir.exists():
        try:
            paths = sorted(
                runs_dir.glob("*.json"),
                key=lambda item: item.stat().st_mtime,
                reverse=True,
            )[:MAX_RECENT_RUNS]
        except OSError as exc:
            raise TestObserverError("Archivio esecuzioni non leggibile.") from exc
    runs: list[dict[str, Any]] = []
    invalid_reports = 0
    for path in paths:
        try:
            runs.append(_mark_stale(_validated_run(path)))
        except TestObserverError:
            invalid_reports += 1
    runs.sort(key=lambda item: item["started_at"], reverse=True)
    active = [run for run in runs if run["state"] in {"RUNNING", "STALE"}]
    return {
        "schema": "chronaura-test-observer/1",
        "updated_at": _utc_now(),
        "evidence_date": catalog_document.get("evidence_date"),
        "evidence_source": catalog_document.get("evidence_source"),
        "evidence_host": catalog_document.get("evidence_host"),
        "catalog": catalog,
        "active_runs": active,
        "recent_runs": runs[:30],
        "issues": [f"{invalid_reports} report di esecuzione non leggibile o non valido."] if invalid_reports else [],
    }
