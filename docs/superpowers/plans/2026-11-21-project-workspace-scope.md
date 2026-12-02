# Project Workspace Scope Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make each Project belong to exactly one workspace and ensure project data and every project reference are readable or executable only inside that workspace, while preserving explicit public/member permissions within it.

**Architecture:** Add a workspace foreign key to Project with a fail-closed migration that derives only unambiguous ownership mappings. Resolve the active workspace at every HTTP boundary, centralize project read/use/manage checks, and carry the workspace through tasks, memory, chat, scene and asynchronous execution paths. Partition project GET cache entries by active workspace.

**Tech Stack:** FastAPI, SQLAlchemy, MySQL migrations, React/TypeScript, Vitest, unittest/MySQL disposable schema, Playwright browser acceptance.

**Spec:** `.specs/mutica-functional-parity/REQUIREMENT.md`; parity audit in `.specs/mutica-functional-parity/DEV.md` (Project workspace audit, 2026-11-21).

## Global Constraints

- A project belongs to one workspace; public visibility and ProjectMember permission apply only inside that workspace.
- Every task whose `project_id` is set must reference a project in the task's workspace.
- A queued or running operation must recheck the project's current workspace and permissions before consuming project context or persisting output.
- Migration must not guess when task/conversation references, owner memberships, project members, or memory-space ownership imply different workspaces; stop with project IDs and a remediation message.
- Do not expose project names or contents in migration diagnostics.
- Preserve read-only/no-write behavior for workspace switching and search.

## Review Focus

- Multiple task workspaces reference one project: migration aborts before assigning a workspace.
- Owner has no workspace or multiple candidate workspaces: migration aborts instead of using workspace 1.
- ProjectMember or memory-space owner lacks membership in the resolved workspace: migration reports the project and aborts.
- Public project or explicit member is accessed from another workspace: API returns the same not-found behavior as other ACL failures.
- Workspace changes after a task/run is queued: executor must not consume or write project context from the old workspace.

## File Map

- `backend/models/project.py`, `backend/migrations.py`: durable Project workspace ownership and migration.
- `backend/services/project_access.py`: centralized workspace-scoped read/use/manage predicates.
- `backend/routes/projects_api.py`, `backend/routes/tasks_api.py`, `backend/routes/metrics_api.py`, `backend/routes/agent_knowledge_api.py`, `backend/routes/knowledge_mounts_api.py`, `backend/routes/agents_api.py`, `backend/routes/orchestration_api.py`: HTTP project resolution and task assignment.
- `backend/services/task_metadata.py`, `agent_chat_tools.py`, `agent_execution_context.py`, `chat_service.py`, `executor_queue.py`, `memory_run_snapshots.py`, `orchestration_executor.py`, `project_file_operations.py`, `team_service.py`: service and async reference checks.
- `frontend/src/utils/requestDedup.ts`, `frontend/src/stores/projects.ts`, `frontend/src/pages/ProjectManager.tsx`: workspace-isolated project directory/cache.
- New MySQL migration/ACL tests and workspace-switch browser acceptance.

### Task 1: Project workspace data migration

**Files:** `backend/models/project.py`, `backend/migrations.py`, `backend/tests/test_migrations.py` or a focused new migration test.

**Interfaces:** Project exposes non-null integer `workspace_id`; migration is `140_project_workspace_scope`.

- [x] Add RED migration tests for a unique owner workspace backfill, a single unanimously referenced task workspace, multiple task workspaces, ambiguous/missing owner membership, and member/memory ownership mismatch.
- [x] Run only the new migration tests and confirm ambiguity fixtures fail with the expected project ID in the diagnostic.
- [x] Add nullable `workspace_id`, derive a single candidate from task/conversation workspace references or the sole owner membership, validate project members and memory-space owners, then set non-null, index and `ON DELETE RESTRICT` FK.
- [x] Verify migration idempotence and both legacy schema and fresh `Base.metadata.create_all` schema paths in disposable MySQL.

### Task 2: Central project workspace permissions and routes

**Files:** `backend/services/project_access.py`, `backend/routes/projects_api.py`, focused project route tests.

**Interfaces:** `can_read_project`, `can_use_project` and `can_manage_project` require a workspace context and enforce equality with `project.workspace_id`; project route dependency stores a membership-checked principal in `request.state.workspace_user`.

- [x] Add RED tests for list/search/detail/create/update/delete and nested project resources across two workspaces, including public and explicit ProjectMember access.
- [x] Enforce active workspace on every project route and assign new projects to it. Router-level `user_in_workspace` resolves membership; every project-specific route uses the validated workspace principal, and create persists that selected workspace.
- [x] Verify forbidden cross-workspace reads use the existing 404 masking contract; verify explicit member roles do not override workspace membership. Disposable MySQL route matrix covers list/search/detail/members/resources/memory/parse/scene and write non-effects, plus public/member access from a different selected workspace.

### Task 3: Task-to-project references

**Files:** `backend/routes/tasks_api.py`, `backend/services/task_metadata.py`, focused task ACL tests.

- [x] Add tests for creating, assigning, moving, grouping and filtering tasks against projects in another workspace, including a task reassigned after project workspace changes.
- [x] Validate `WorkItem.workspace_id == Project.workspace_id` at project-reference writes and reads. MySQL composite FK blocks inconsistent persisted references; route filters/details/group/facets enforce selected workspace before project access.
- [x] Verify list, detail, grouping, facets, project membership revocation and status updates do not reveal foreign-workspace project data. Disposable MySQL task-reference matrix passed 7/7, including revoked ProjectMember access and no status mutation.

### Task 4: Project-linked routes and services

**Files:** metrics, agent knowledge, knowledge mounts, agent deletion cleanup, orchestration, team cleanup, agent chat tools, file operations, chat/execution/memory/scene/task executor services; focused module tests.

- [ ] Add RED cross-workspace tests for metrics, mounts, tool calls, file operations and deletion/reference checks.
- [ ] Pass workspace context explicitly into service predicates from HTTP principals, conversations, task runs and scene runs.
- [ ] Revalidate workspace on execution start and before applying asynchronous output; preserve valid public scene/knowledge references only where their own visibility rules allow it.

### Task 5: Frontend and browser acceptance

**Files:** `frontend/src/utils/requestDedup.ts`, project store/list tests, `scripts/e2e/browser_flow.cjs`.

- [x] Partition same-origin API GET cache/in-flight keys by active workspace (implemented before this plan; `request-dedup.test.ts` 13/13).
- [x] Ensure project store/list fetches reload on workspace switch and do not append projects from a previous workspace.
- [x] Add browser flow that creates/loads two workspace project sets, switches workspace inside the cache TTL, and verifies lists/search/details stay isolated (offline and online Chromium acceptance).

### Task 6: Integrated verification

- [ ] Run focused migration, project API, task reference, service execution and ACL MySQL modules on disposable schemas.
- [x] Run frontend full Vitest, typecheck, lint and production build (61/61 files, 541/541; `typecheck`, `lint`, and production build exit 0).
- [x] Run offline and online Chromium acceptance with workspace switching and project references (36 checks per mode, no console errors).
- [ ] Run the complete current-worktree backend MySQL suite after all backend changes and verify the disposable schema is removed.
- [ ] Review the full project-workspace diff and update T09/T08 evidence without claiming unrelated parity items are complete.
