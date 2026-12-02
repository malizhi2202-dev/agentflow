# Mutica run_only Task Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Make automation `run_only` triggers create and track a normal dispatched task like Mutica Autopilot.

**Architecture:** Reuse AgentFlow `WorkItem` and `WorkItemRun` creation/dispatch. Keep `AutomationRun` running while the linked task executes, and reconcile task terminal state from the existing automation dispatcher. No schema change.

**Tech Stack:** FastAPI, SQLAlchemy, MySQL, unittest, existing task dispatcher.

**Spec:** `docs/superpowers/specs/2026-11-17-mutica-run-only-task-design.md`

## Global Constraints

- MySQL is the only supported persistence backend.
- Preserve caller/Agent permissions and normal task dispatch semantics.
- Reuse the unique `WorkItem.automation_run_id` link for crash-safe idempotency.
- Do not create an issue for `run_only`.

## Review Focus

- Crash between task commit and run-link update: assert a retry does not duplicate a task.
- Active offline task: assert automation recovery does not fail or retry it.
- Squad leader task: assert root task association resolves after leader execution.
- Task failure/cancellation: assert the automation run reaches the matching terminal state.

### Task 1: Queue run_only as a durable task

**Files:** `backend/services/automation_executor.py`, `backend/tests/test_automation_executor.py`

- [x] Change the existing `run_only` test to expect one queued `WorkItem`/`WorkItemRun`, linked `task_id`, status `running`, and zero normal automation chat calls.
- [x] Run it and verify it fails because run_only currently calls `ChatService.send_message` and completes immediately.
- [x] Route run_only through the existing idempotent task creation/dispatch helper while preserving task-based result collection.
- [x] Re-run the focused test and automation executor tests.

### Task 2: Reconcile task results into automation history

**Files:** `backend/services/automation_executor.py`, `backend/tests/test_automation_executor.py`, `backend/main.py`

- [x] Add tests for successful, failed, cancelled, and still-active linked tasks; assert active tasks are excluded from stale automation recovery.
- [x] Run the tests and confirm they fail before reconciliation exists.
- [x] Reconcile the linked task tree and its `WorkItemRun` statuses in the automation dispatcher; make stale recovery ignore runs that are actively owned by the task queue.
- [x] Run automation + task dispatch MySQL test groups.

### Task 3: Verify deployment and documentation

**Files:** `docs/multica-functional-alignment.md`

- [x] Record the Mutica semantic comparison and implementation evidence.
- [x] Run MySQL backend regressions, compileall and `git diff --check`; restart backend only after tests pass.
- [x] Verify service health and a real API-triggered task flow in an isolated MySQL schema.
