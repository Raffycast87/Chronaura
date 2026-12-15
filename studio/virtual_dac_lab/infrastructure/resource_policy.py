"""Best-effort, offline-only resource limits for the Lab subprocess."""
from __future__ import annotations
import os

SCIENTIFIC_THREAD_ENV = (
    "OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"
)


def apply_worker_limits() -> dict:
    """Lower worker priority and cap numerical libraries to one thread.

    This reduces interference but does not itself prove a realtime-safe CPU budget.
    """
    nice_applied = False
    if os.name == "posix":
        try:
            os.nice(10)
            nice_applied = True
        except OSError:
            pass
    for name in SCIENTIFIC_THREAD_ENV:
        os.environ[name] = "1"
    return {"nice_plus_10_applied": nice_applied, "scientific_threads": 1}
