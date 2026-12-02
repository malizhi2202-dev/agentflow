# Runtime Update Request Protocol Implementation Plan

> **For agentic workers:** Implement inline with TDD. Each task is a separate test cycle.

**Goal:** Implement the durable AgentFlow side of Mutica RT-03: an authorized user creates and polls a runtime update request, the exact registered executor claims it and reports a terminal result, and stale requests reach deterministic timeout states.

**Architecture:** Add a MySQL-backed `RuntimeUpdateRequest` and service modeled on the existing runtime model-discovery request flow. Reuse executor authentication and runtime ownership; serialize creation/claim operations on the `RuntimeRegistry` row; do not execute arbitrary commands from request data. Keep the updater adapter separate because AgentFlow registers external CLIs while Mutica updates its own CLI artifact.

**Tech Stack:** FastAPI, SQLAlchemy, MySQL migrations, existing runtime daemon HTTP client, `unittest` and the disposable-MySQL harness.

**Spec:** `.specs/mutica-functional-parity/CROSSWALK.md` RT-03; `.specs/mutica-functional-parity/CANDIDATE-LEAVES.md` RT-03.

## Global Constraints

- MySQL is the only supported application database.
- Update requests must be scoped to one exact runtime and one authorized owner.
- Executor claims and reports must match the runtime's currently registered executor.
- Never accept an executable or shell fragment from the update request.
- A process restart must not replay an update already claimed by a daemon; an uncertain running request times out for human inspection.
- Full backend/frontend/browser/deployment acceptance is reserved for the frozen delivery version.

## Review Focus

- Concurrent duplicate requests: exactly one active update per runtime; assert conflict and one persisted active row.
- Offline runtime: request remains pending until claim timeout, with no false failure or execution.
- Stale or cross-runtime report: cannot mutate another request; terminal duplicate reports are idempotent.
- Executor replacement/revocation: old executor cannot claim or report after identity changes.
- Output/error data: bounded, plain text only, and never includes request-supplied commands or credentials.

## File Map

- Create `backend/models/runtime_update.py`: persistent request record.
- Create `backend/services/runtime_update.py`: request state machine and ownership/lease checks.
- Modify `backend/models/__init__.py`, `backend/migrations.py`: register model and reversible migration.
- Modify `backend/routes/runtimes_api.py`: authenticated owner request/create/poll and executor claim/report endpoints.
- Modify `scripts/runtime-daemon.py`: poll/claim/report protocol after update-target behavior is confirmed.
- Create `backend/tests/test_runtime_updates.py`: disposable-MySQL API lifecycle and ACL cases.
- Modify `.specs/mutica-functional-parity/CROSSWALK.md`, `TASK.md`, and leaf evidence after verified behavior.

## Tasks

### Task 1: Durable request state machine

- [x] Add tests for owner request persistence, active-request conflict, timeout, retention, exact executor claim, idempotent terminal report, and old-schema migration.
- [x] Run the first new lifecycle test and confirm it fails because the route does not exist (HTTP 404).
- [x] Implement migration 186 and `RuntimeUpdateRequest` with pending/running/completed/failed/timeout states, target version, initiator, bounded output/error, timestamps, and runtime FK cascade.
- [x] Implement service operations: owner-only initiate/read, exact-executor claim/report, 120-second pending timeout, 150-second running timeout, 5-minute retention, and no replay after running state across daemon restart.
- [x] Run focused disposable-MySQL tests and migration-discipline tests: 22/22; adjacent runtime model-discovery tests: 9 passed, 2 conditionally skipped.

### Task 2: API contract

- [x] Add route tests for owner create/poll, non-owner/admin/public denial, wrong runtime ID, request conflict, invalid target/status, and executor mismatch.
- [x] Implement user routes `POST/GET /api/runtimes/{runtime_id}/update[/<request_id>]` and executor claim/result routes using the existing executor headers.
- [x] Run focused API tests and the shared runtime-model-discovery module because `runtimes_api` changed.

### Task 3: Daemon executor adapter

- [ ] Resolve the update target from the user’s answer: registered external CLI, AgentFlow runtime-daemon, or deployment-managed upgrade.
- [ ] Implement only a fixed, allowlisted updater for the selected target; no shell interpolation or arbitrary executable input.
- [ ] Test command construction, target-version verification, task-busy fencing, process restart, result retry, and unsupported targets with fake local executables.
- [ ] Run the daemon’s focused unit tests and a real HTTP + disposable-MySQL lifecycle using a fake updater.

### Task 4: Acceptance evidence

- [ ] Record the exact Mutica source behavior, AgentFlow updater target decision, commands/results, and remaining same-version limitations.
- [ ] Update the RT-03 leaf state only to the level the evidence proves; do not count protocol tests as successful real CLI upgrade.
- [ ] Keep full delivery gates for T19 after version freeze.
