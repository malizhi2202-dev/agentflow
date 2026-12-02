# Automation Project Binding Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add an optional, permission-checked Project binding to Automation and propagate its immutable run snapshot into normal project tasks.

**Architecture:** Store nullable `automations.project_id` with a restrictive Project foreign key. Include the association in immutable RuleVersion snapshots; validate at create/update and reauthorize the run initiator immediately before dispatch. Both Automation execution modes keep using `_ensure_automation_task`, which passes the snapshot to `collab_service.create_item`; the UI reads current usable Projects and edits this association in its own section.

**Tech Stack:** FastAPI, SQLAlchemy, MySQL migration runner, React/TypeScript, existing unittest and frontend test harnesses.

**Spec:** `docs/superpowers/specs/2026-11-30-automation-project-binding-design.md`; delivery target: `.specs/AGENTFLOW-DELIVERY-GOAL.md`, PRO-04.

## Global Constraints

- The delivery goal requires real behavior from user entry through persistence, queue/worker, permissions, and failure recovery; UI/API shape alone is not acceptance.
- Reuse frozen evidence and do not rerun unrelated project, Scene, broad-suite, deployment, or T19 gates.
- MySQL remains the only application datastore; do not introduce SQLite.
- Do not promote T09 leaf status based only on this bounded implementation; record any residual runtime/browser comparison gap.
- Preserve the existing shared dirty worktree; touch only files listed below and never reset unrelated modifications.

## Review Focus

- Public Project read access mistaken for project-use access → test public outsider denied at create/update.
- Workspace mismatch or missing membership → test foreign-workspace binding denied.
- Project access revoked after enqueue → test executor fails before WorkItem creation.
- Rule changed after a run was queued → test queued run uses its immutable old binding.
- Project deletion while referenced → test HTTP 409 with no deletion side effects.

---

### Task 1: Project association, snapshot, and executor gate

**Files:**
- Modify: `backend/models/automation.py`
- Modify: `backend/migrations.py`
- Modify: `backend/services/automation_service.py`
- Modify: `backend/services/automation_executor.py`
- Modify: `backend/tests/test_automations_v2.py`
- Modify: `backend/tests/test_automation_executor.py`
- Modify: `backend/tests/test_migrations.py`

**Interfaces:**
- `Automation.project_id: int | None`.
- `create(..., workspace_id=...)` and `update_sections(..., actor=...)` accept `project_id: int | None` and validate via `services.project_access.can_use_project` plus exact workspace equality.
- `record_rule_version` serializes `project_id`; old rows without the key remain unbound.
- Executor denies dispatch if the snapshotted Project is missing, out of workspace, or no longer usable by `_run_actor`; otherwise `_ensure_automation_task` passes that ID to `create_item`.

- [x] Add failing MySQL/API tests for create/change/clear, invalid IDs, same-workspace use authorization, and versioned `project_id` readback.
- [x] Add failing executor tests for snapshot behavior, revoked-project denial before WorkItem creation, and project propagation through both execution modes.
- [x] Add a failing migration test for nullable project binding, index/FK, and idempotent application.
- [x] Run the targeted tests and confirm failures identify missing Project binding behavior.
- [x] Implement migration `205_automation_project_binding`, model field, service validation/versioning, dispatch reauthorization, and task propagation.
- [x] Run the same targeted tests and confirm they pass.

### Task 2: API readback, UI binding, and Project deletion guard

**Files:**
- Modify: `backend/services/automation_service.py`
- Modify: `backend/routes/projects_api.py`
- Modify: `backend/routes/automations_api.py`
- Modify: `backend/tests/test_automations_v2.py`
- Modify: `backend/tests/test_project_planning.py`
- Modify: `frontend/src/stores/projects.ts`
- Modify: `frontend/src/stores/automations.ts`
- Modify: `frontend/src/pages/Automations.tsx`
- Modify: `frontend/src/__tests__/automations-nine-sections.test.tsx`

**Interfaces:**
- Automation readback includes `project_id` and safe `project_name`.
- Project readback includes `can_use` for the signed-in workspace actor.
- `PUT /api/automations/{id}` accepts only the `project_id` section; null clears it.
- Deleting a referenced Project returns 409 and leaves it intact.
- UI has one optional Project selector at create and a separately saved binding section for existing Automation.

- [x] Add failing API tests for reference conflict on Project deletion and Project-name/readback permissions.
- [x] Add failing UI tests for selector options, create payload, binding clear/change payload, and displayed current binding.
- [x] Run targeted backend/UI tests and confirm expected failures.
- [x] Implement Project `can_use` readback, Automation Project serialization/config UI, and Project-delete 409 guard.
- [x] Run focused backend and frontend tests plus TypeScript check for changed files.
- [x] Record test output, residual live-runtime/browser gap, and unchanged T09 counts in PRO-04 evidence and delivery status.

**Timebox:** Four active hours. Stop after the listed acceptance checks; leave real provider/runtime comparison and T19 gates for their scheduled batches.
