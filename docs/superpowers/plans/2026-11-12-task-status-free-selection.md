# Task Status Free Selection Implementation Plan

> **For agentic workers:** Use `superpowers:executing-plans` to implement this plan task by task. Steps use checkbox syntax for tracking.

**Goal:** Let an authorized task manager select any of the other six built-in statuses while keeping Agent runs, notifications, and task views consistent.

**Architecture:** Keep `WorkItem.status` as the task's display and coordination state and `WorkItemRun.status` as the execution state. One backend status-transition service owns validation, run cancellation requests, evidence warnings, and notifications. The frontend renders all seven statuses in canonical order, with the current value marked; it never decides whether a transition is legal.

**Tech Stack:** FastAPI, SQLAlchemy, MySQL/SQLite migrations, React, Vitest, pytest.

**Spec:** User decision in this conversation on 2026-11-12: allow direct selection of task status, following Multica's property picker pattern.

## Global Constraints

- Keep the seven existing status keys: `backlog`, `todo`, `in_progress`, `in_review`, `blocked`, `done`, `cancelled`.
- Keep `triage_state` separate from task status. A status choice must not silently mark a task triaged.
- Preserve completed output and audit history when a running task is cancelled.
- Do not grant status editing to readers who lack task management permission.
- Existing archived teams remain read-only.

## Review Focus

- Status changes while a queued run exists: the old run must not start after the task becomes done/cancelled.
- Status changes while a run is executing: its eventual result must not overwrite a newer task decision or trigger child actions after cancellation.
- Reopening done/cancelled tasks: historical runs remain immutable; reopening does not silently rerun an Agent.
- Completing without evidence: the existing warning and inbox notification remain visible.
- Repeated identical requests and concurrent status changes: no duplicate notifications or Agent runs.

---

### Task 1: Status contract and transition service

**Files:** `backend/services/collab_service.py`, `backend/models/collab.py`, `backend/tests/test_collab.py`.

**Interface:** `change_status(db, item, actor, new_status, evidence=None)` accepts any built-in status other than the current one. It returns the new task and transition effects without creating an Agent run itself.

- [ ] Add tests for every source/target pair, unknown status, same-status idempotency, and archived-team guard through the route.
- [ ] Replace the stepwise `TRANSITIONS` matrix with the seven-status selection rule; keep evidence handling and notification behavior in one service.
- [ ] Ensure status history or an audit entry records actor, old value, new value, and time so direct jumps remain explainable.
- [ ] Run `backend/tests/test_collab.py` and relevant route tests.

### Task 2: Reconcile task status with queued and running Agent work

**Files:** `backend/models/collab.py`, `backend/migrations.py`, `backend/services/collab_service.py`, `backend/main.py`, `backend/tests/test_v25_assign_run.py`.

**Interface:** A status move to `done` or `cancelled` cancels queued runs and requests cancellation of running runs; `execute_queued_task_run` checks the request before publishing results or child actions. Existing output remains in run history. `blocked` and `in_review` do not create fresh automatic runs.

- [ ] Add tests for queued run cancellation, a running run finishing after a terminal status decision, and reopening without rerun.
- [ ] Add durable cancellation fields and migration. Use compare-and-set claims so a worker cannot start a cancelled queued run.
- [ ] When the LLM provider cannot be interrupted, report “停止中” until it returns, then retain its output but suppress side effects; do not claim immediate process termination.
- [ ] Keep automatic dispatch only for the documented entry path into runnable `todo`/`in_progress` with `triaged` and a runnable Agent/Team assignee. Other direct status jumps do not launch a run.
- [ ] Run worker and migration tests on SQLite, then verify migration on the local MySQL test service.

### Task 3: Notifications and task-tree behavior

**Files:** `backend/services/collab_service.py`, `backend/services/team_agent_actions.py`, `backend/services/team_service.py`, `backend/routes/tasks_api.py`, corresponding backend tests.

- [ ] Test and preserve `in_review` review request, `done` missing-evidence warning, failure-notification archive, and ordinary status notification for direct jumps.
- [ ] Prevent Agent actions from changing a task already cancelled/completed by a newer human decision.
- [ ] Keep parent status independent of child status except the existing `todo → in_progress` promotion when a child actually starts; never auto-complete or auto-cancel a parent.
- [ ] Verify team leader task deduplication after reopening and repeat assignment.

### Task 4: One inline status picker across task surfaces

**Files:** `frontend/src/stores/collab.ts`, `frontend/src/pages/TaskDetail.tsx`, `frontend/src/components/task/TaskCard.tsx`, `frontend/src/pages/Tasks.tsx`, `frontend/src/pages/ProjectDetail.tsx`, `frontend/src/styles/project-tasks.css`, focused Vitest tests.

- [ ] Replace `NEXT_STATUS` use in the detail property picker with all seven options, grouped by four lifecycle categories and marking the current value.
- [ ] Keep the existing property row as the trigger. Show no extra status form or button. Show the server's refusal or warning inline.
- [ ] Align the board card and project task surface with the same status choices or route them to the detail picker, so users do not see conflicting rules.
- [ ] Update four-column board grouping and filters only if needed; all seven keys remain individually filterable.
- [ ] Test keyboard selection, current-status no-op, completion warning, and permission-disabled view; run typecheck/build and browser interaction checks.

### Task 5: End-to-end verification

**Files:** Tests only unless a concrete failure is found.

- [ ] On the local MySQL test service, exercise `backlog → done`, `done → todo`, `cancelled → in_progress`, and `in_progress → cancelled` with queued and running-run fixtures.
- [ ] Verify task detail, board, project tasks, team tasks, inbox, and execution log show the same resulting state after reload.
- [ ] Confirm no Agent run starts from a terminal/review/blocked status jump, no cancelled queued run is picked up, and no completed output is lost.
- [ ] Record the actual test results and any provider-level cancellation limit before declaring completion.
