# QA-OP-01 Recovery Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Restore a traceable Operator Simulator harness so the existing GUI contract tests can execute the user journeys they reference, without changing production GUI or Engine behavior.

**Architecture:** First recover the exact expected harness interface from all callers, history, and repository conventions. Then implement the smallest deterministic, offline-only simulator satisfying those contracts. Keep browser/API simulation separate from production code and explicitly prohibit real Engine, ALSA, device, VM42, or hardware actions.

**Tech Stack:** Python 3.12-compatible standard library, pytest, existing ChronAura Studio test conventions; Playwright only if already declared and available.

**Spec:** `MASTER_EXECUTION_LEDGER.md` GUI-06 and QA-OP-01 entries; `docs/execution/GUI-06_CONTRACT_QA_REVIEW_2026-12-17.md`; `docs/execution/GUI-06_WORKFLOW_AUDIT_2026-12-17.md`; `studio/tests/test_workspace_navigation_contract.py`.

## Global Constraints

- Never modify `main` directly; work on `gui-06/qa-op-01-recovery`.
- Do not change production GUI, Engine, DSP, API payloads, or hardware-facing code in this recovery task.
- No real Engine, ALSA, physical endpoints, VM42, or hardware access; all scenarios must be deterministic and offline.
- Do not fabricate prior test outcomes or mark QA-OP-01 verified until commands actually run and outputs are captured.
- Preserve existing scenario IDs and expected caller-facing interface; do not replace assertions with weaker tests.
- Keep the official Ledger as the only project status source.

## Review Focus

- Missing or renamed harness symbols referenced by current tests.
- Test collection/import side effects that could touch host audio or hardware.
- Scenario ordering and shared-state leakage between tests.
- One-Touch destination behavior on success, failure, and cancellation.
- Clear distinction between simulated API state and real Engine/device readiness.

---

### Task 1: Establish the exact harness contract

**Files:**
- Read: `studio/tests/test_workspace_navigation_contract.py`
- Read: `tests/operator_simulator_agent.py` (if present in branch history or another tracked location)
- Read: `.clinerules/07-operatore-simulato.md`
- Read: `docs/execution/GUI-06_CONTRACT_QA_REVIEW_2026-12-17.md`

**Interfaces:**
- Consumes: the exact imports, class/function names, CLI entry points, and scenario IDs used by existing callers.
- Produces: a documented contract table mapping every caller to its required simulator behavior.

- [ ] Enumerate every reference to `operator_simulator_agent.py` and every U/J scenario reference in tests and rules.
- [ ] Inspect repository history and tracked files for an earlier implementation; do not reconstruct from scenario labels alone.
- [ ] Record the exact missing symbols and expected behavior in a focused test/contract note.
- [ ] Confirm no existing CI workflow already runs the intended scenarios.

### Task 2: Reconstruct the smallest offline simulator

**Files:**
- Create: `tests/operator_simulator_agent.py`
- Test: existing callers in `studio/tests/test_workspace_navigation_contract.py`
- Modify: only a focused simulator test file if required by the recovered contract.

**Interfaces:**
- Produces only the exact symbols and behavior proven necessary by Task 1.
- Must expose deterministic simulated state and explicit reset/cleanup; must not import or invoke production Engine/ALSA/device-control paths.

- [ ] Write/extend a failing test for each recovered public symbol and scenario contract.
- [ ] Run the focused tests and capture the expected failure before implementation.
- [ ] Implement the minimal simulator with explicit sandbox-only fixtures/state.
- [ ] Verify failure paths and cleanup; ensure simulated readiness never reports real Engine/device readiness.
- [ ] Run focused tests and capture output.

### Task 3: Verify GUI-06 QA gate

**Files:**
- Test: `studio/tests/test_workspace_navigation_contract.py`
- Test: any directly affected simulator tests.
- Modify: `MASTER_EXECUTION_LEDGER.md` only after evidence exists.

- [ ] Run the full relevant Python test selection in the supported project environment.
- [ ] Run Python compile/import checks for the simulator.
- [ ] If Playwright and browser dependencies are already available, run the documented mock-browser journeys; otherwise record NOT RUN with the precise missing dependency.
- [ ] Confirm no real Engine/ALSA/hardware path was invoked.
- [ ] Update QA-OP-01 and GUI-06 Ledger evidence with exact commands, counts, environment, and limitations; do not promote status on partial evidence.

## Execution Notes

The current `main` branch returns HTTP 404 for `tests/operator_simulator_agent.py`, while the existing Studio contract test references that path. This establishes a missing-file condition on the inspected branch, not the historical reason for its disappearance. Repository-history and caller-interface investigation is mandatory before reconstruction.

