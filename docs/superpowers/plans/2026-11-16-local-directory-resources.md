# Local Directory Resources Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add Mutica-compatible executor-bound local directory resources with safe in-place and Git worktree execution.

**Architecture:** Extend project resources with executor binding and execution mode. The API enforces project/executor ownership and redacts machine paths from non-owners. The matching daemon validates and uses the path; the web server never accesses it. In-place uses a canonical-path cross-process lock; worktree mode uses the existing local Git/workspace event lifecycle.

**Tech Stack:** FastAPI, SQLAlchemy, existing migration runner, Python runtime daemon/CLI executor, React/Vite, unittest, existing isolated HTTP acceptance scripts.

**Spec:** `docs/superpowers/specs/2026-11-16-local-directory-resources-design.md`

## Global Constraints

- Only the exact owning executor may receive a local path.
- The web server never stats or opens a submitted local path.
- Project member reads omit host paths; only project owner/admin sees them.
- Worktree failures never fall back to in-place execution.
- In-place execution never commits, resets, stashes, switches or deletes user files.
- Every run continues using the task originator's authorization identity.

## Review Focus

- Two differently spelled/symlinked paths point to one directory: prove lock serialization uses realpath.
- A wrong executor claims the task: prove no local path is in its response.
- A project member fetches resource metadata: prove absolute path is redacted.
- The configured path is `/`, a home/system path, missing, relative, or a file: prove daemon rejects before CLI spawn.
- Worktree input contains staged, unstaged and untracked files: prove source remains unchanged and worktree receives the intended state, or fails while retaining recoverable data.

---

### Task 1: Executor-bound resource schema and API

**Files:**
- Modify: `backend/models/project_resource.py`
- Modify: `backend/models/__init__.py` if model registration is needed
- Modify: `backend/migrations.py` (next migration after 075)
- Modify: `backend/routes/projects_api.py`
- Test: `backend/tests/test_project_resources.py`, `backend/tests/test_migrations.py`

**Interfaces:**
- Add nullable `executor_id` (FK to runtime_executors), `execution_mode` (`in_place` or `worktree`) and `local_path` fields.
- Extend `ProjectResource.to_dict(*, include_local_path: bool = False)`; local resources return `path_configured` when path is redacted.
- POST local resource accepts `{type:"local_directory", executor_id, local_path, execution_mode}`. It verifies the executor is active and belongs to the project owner; it does not inspect the path.
- Permit at most one local resource per `(project_id, executor_id)`; add a migration-safe unique index and rollback.
- For list/detail JSON, include the local path only for project owner/admin. For task claims, include it only where `resource.executor_id == executor.id`.

- [x] Write tests for owner CRUD, non-owner rejection, executor mismatch, one-local-resource-per-executor, and path redaction.
- [x] Run focused tests and confirm expected failures.
- [x] Implement migration/model/API behavior.
- [x] Run focused tests and migration tests.

### Task 2: Project resource UI

**Files:**
- Modify: `frontend/src/stores/projects.ts`
- Modify: `frontend/src/pages/ProjectDetail.tsx`
- Test: `frontend/src/__tests__/project-resources.test.tsx` (create if needed)

**Interfaces:**
- Resource type includes `github_repo | local_directory`, optional executor/mode, redacted path status.
- Fetch owned executor and runtime rows using existing `useRuntimes` store; choices require `mine && executor_active && task_execution_ready`.
- Add a local directory form with absolute path, executor selection, mode choice, and explicit in-place warning. Never render a redacted path as blank or editable.
- Render directory resources with executor machine name and mode; allow owner/admin update/remove.

- [x] Write UI tests for adding, validating and redacting local directory resources.
- [x] Verify RED, implement the UI, run its test file and TypeScript check.

### Task 3: Daemon path validation and in-place execution

**Files:**
- Modify: `scripts/runtime_workspace.py` or create `scripts/runtime_local_directory.py`
- Modify: `scripts/runtime_executor.py`
- Test: `backend/tests/test_runtime_workspace.py`, `backend/tests/test_runtime_executor_client.py`

**Interfaces:**
- `validate_local_directory(path: str) -> Path` resolves realpath and rejects unsafe roots/system directories, absent/non-directory/unreadable/unwritable paths.
- `LocalDirectoryLock(path: Path)` acquires an OS file lock keyed by canonical path with polling/cancellation; heartbeat continues while waiting.
- `prepare_workspace` accepts a matching `local_directory`; `in_place` returns cwd=the canonical directory and no disposable worktree metadata.
- Executor verifies claimed `executor_id` matches its own identity before considering any local path.

- [x] Add failing tests for unsafe paths, aliases locking the same real directory, cancellation while waiting, and in-place cwd/source preservation.
- [x] Run tests and confirm failures.
- [x] Implement validation, lock, heartbeats and in-place dispatch.
- [x] Run runtime/workspace tests.

### Task 4: Local repository worktree mode

**Files:**
- Modify: `scripts/runtime_workspace.py`
- Modify: `scripts/runtime_executor.py`
- Test: `backend/tests/test_runtime_workspace.py`, `backend/tests/test_runtime_executor_client.py`

**Interfaces:**
- Add `prepare_local_worktree(resource, task, run_id, root, resume=None)`.
- Require an existing Git repository with at least one commit; never fall back to in-place.
- Snapshot staged/unstaged/untracked user state with explicit file/byte limits, replay it into per-run worktree, and fail with preserved workspace on conflicts/limits.
- Collect changed file/diff and persist existing workspace events; commit Agent changes to a task branch in the local repository without modifying the source checkout's index, branch or files.
- Serialize conflicting operations on a realpath-keyed lock and reuse the existing terminal cleanup policy.

- [x] Add tests for staged/unstaged/untracked replay, concurrent worktrees, retry continuation, non-Git rejection, conflict retention/reuse, cleanup, symlink-to-source rejection and source checkout/index invariance.
- [x] Implement worktree creation, incremental source snapshot merge, bounded untracked replay, durable task branches/diffs and fail-closed executor capability negotiation; workspace/resource/claim/daemon tests passed.

### Task 5: Real DSh/Codex acceptance and docs

**Files:**
- Modify/create: `scripts/e2e/run_project_executor_acceptance.py`
- Modify: `docs/multica-functional-alignment.md`
- Modify: `docs/superpowers/plans/2026-11-16-agentflow-code-executor.md`

- [x] Extend isolated HTTP/SQLite + real daemon acceptance with executor-bound local resources in both `in_place` and `worktree` modes.
- [x] Run DSh and Codex separately for local `worktree`; both report the capability and complete the real task with durable branch/diff, unchanged source checkout and cleaned worktree. Earlier DSh/Codex in-place acceptances are documented in the alignment record.
- [x] Run full backend/frontend/type/build checks after the worktree and capability changes; document completed vs remaining Mutica differences.

Task 4/5 final verification (2026-11-16): backend `-W error::DeprecationWarning` full suite **1080 passed**; frontend **41 files / 343 tests passed**; `npm run build` (TypeScript + Vite) passed. Real isolated HTTP + SQLite + daemon + CLI acceptance passed for all four combinations: DSh/Codex × local_directory `in_place`/`worktree`. Worktree runs persisted branch/diff, retained source checkout status and local index unchanged, hid the host path in run summary/events and cleaned the disposable worktree. In-place runs modified only their disposable acceptance directory. Current deployment processes were not restarted.
