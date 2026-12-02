# Public Knowledge Source Mounts Implementation Plan

> **For agentic workers:** Use the native implementation path already authorized by the user; execute each task with a test-first cycle and preserve the broader parity goal.

**Goal:** Let a user publish a knowledge source and mount its live, indexed reference into a project or Agent without transferring connector credentials or owner privileges.

**Architecture:** Add source visibility and typed Project/Agent mount relations. A single permission-aware resolver returns only safe metadata and indexed document chunks; it never returns connection configuration or file paths. Runtime context uses the current caller and the target Project/Agent ACL, fingerprints source generations, and drops stale results when a source is revoked, changed, disabled, or deleted.

**Tech Stack:** FastAPI, SQLAlchemy, MySQL migrations, React, Vitest, unittest/MySQL disposable schemas.

**Spec:** `.specs/mutica-functional-parity/REQUIREMENT.md` (confirmed public-reference semantics); current gap matrix in `.specs/mutica-functional-parity/DEV.md`.

## Global Constraints

- Public grants view access; it does not grant source-owner, Agent, Project, or connector credentials.
- Mounts are live references, not copied records; re-check source and target permissions at read and runtime boundaries.
- Cross-owner public sharing is read-only and limited to safe source metadata plus successfully indexed document chunks.
- Never serialize `config_json`, connection URL, local file path, owner IDs, or secret fields to a non-owner.
- Keep MySQL as the only database and use disposable `af_test_*` schemas for backend verification.

## Review Focus

- Private source mounted across owners: reject with hidden-resource semantics; owner mounting own source is allowed.
- Source becomes private, disabled, stale, or deleted after mount: mark unavailable and stop injecting new context.
- Source generation changes while the model is running: discard stale response using existing run-source fencing.
- Public Agent has a private source mount: non-owner caller must not receive it.
- Public response shape and error logs: must contain no credentials, path, owner ID, or document excerpt beyond explicitly indexed shared chunks.

---

### Task 1: Source visibility and typed mount persistence

**Files:** `backend/models/knowledge_source.py`, `backend/models/knowledge_mount.py` (new), `backend/models/__init__.py`, `backend/migrations.py`, migration tests.

**Interfaces:** Add `KnowledgeSource.visibility` (`private|public`, default `private`); add `ProjectKnowledgeSourceMount` and `AgentKnowledgeSourceMount`, each uniquely keyed by target ID and `knowledge_source_id`, with cascading FKs and `mounted_by`.

- [x] Add MySQL migration for the visibility column and both mount tables; prove it is idempotent and preserves existing sources as private.
- [x] Add failing model/migration tests for uniqueness, FK cleanup, and private backfill.
- [x] Implement the models and migration.
- [x] Run focused disposable-MySQL migration tests.

### Task 2: Permission-aware knowledge source API

**Files:** `backend/routes/agent_knowledge_api.py`, `backend/routes/projects_api.py` or a focused `backend/routes/knowledge_mounts_api.py`, `backend/main.py`, backend route tests.

**Interfaces:** Owner-only visibility update; authenticated public-source catalog; Project and Agent mount list/add/remove endpoints. Cross-owner mount requires `visibility=public`; target must be owned by the caller. Serialize only safe metadata and `available` state.

- [x] Add failing HTTP tests for owner/public/private/foreign target and secret-field redaction paths.
- [x] Implement a source resolver for list/add ACL and safe metadata serialization.
- [x] Revoke public visibility and assert an existing mount becomes unavailable immediately while still removable.
- [x] Run focused MySQL API tests (5/5).

### Task 3: Live indexed-content runtime resolution

**Files:** `backend/services/agent_execution_context.py`, `backend/services/memory_run_snapshots.py`, relevant chat/task/scene tests.

**Interfaces:** Resolve mounted source chunks by `(caller, target, current source generation)`; return prompt text plus hash-only source fingerprints. Never use connector config for a cross-owner mount.

- [x] Add failing test for Agent target context, public indexed chunks, and live revocation fencing.
- [x] Revalidate mounted-source authorization, target mount, status, and index generation at execution snapshot boundaries.
- [x] Run focused disposable-MySQL mount API (5/5) and Agent execution-context regression (45/45).
- [x] Project task prompts consume `_project_context`; project-originated scene calls now inherit the source conversation project/workspace into `SceneRun` and node conversations, including durable recovery and live source-revocation fencing. Added migration 126 and RED→GREEN coverage for safe prompt injection, secret/path exclusion, private-project ACL denial, workspace preservation, legacy backfill, and in-flight unmount cancellation.

### Task 4: Project and Agent UI

**Files:** `frontend/src/components/project/ProjectMemorySpace.tsx`, `frontend/src/components/agent-detail/MemoryPane.tsx`, API helpers, related Vitest files.

- [x] Add failing UI tests for public/private visibility, source picker, mount/unmount, unavailable source, and safe metadata-only rendering.
- [x] Add concise mount controls to the existing Project memory and Agent memory sections; do not add another oversized page.
- [x] Run focused UI tests, complete frontend suite, lint, typecheck, and production build. Focused integration files 26/26 after adding the >100 source paging case; final full suite 55 files / 514 tests passed after resolving the duplicate accessible button name.

### Task 5: Evidence and parity ledger

**Files:** `.specs/mutica-functional-parity/TASK.md`, `.specs/mutica-functional-parity/DEV.md`.

- [ ] Record the remaining cross-resource source × target × action × revoke matrix; KnowledgeSource Project/Agent mounts, project tasks, and project-originated scene execution have focused evidence, but other resource classes remain open.
- [ ] Keep T18/T19 open for other resource classes until each is implemented or proven an intentional difference.

#### 2026-11-26 source-audit additions (AgentFlow extensions, not Mutica parity)

- [ ] Exercise every caller independently: `chat_service.memory_knowledge_context`, executor task prompt construction, project `_project_context`/project-originated scene, automation dispatch, and Team Leader `team_agent_actions.py` read/cite paths. For each, vary private/public/disabled/unindexed/revoked sources, project/Agent owner and member, and cross-owner target. Confirm current caller permissions are used and no Agent owner or source-owner privilege is inherited.
- [ ] Verify source-generation changes and revoke/delete between snapshot, model response, and publication: no stale answer, task output, citation or patch may publish after the source is unavailable; retain only allowed hash/fingerprint evidence.
- [x] `KnowledgeSource.delete_source` now removes only document chunks whose JSON `source_id` matches the deleted source and removes the vetted upload file after commit. Disposable-MySQL regression verifies deleting one source preserves another source's chunk and file. Focused test: `test_delete_source_removes_only_its_uploaded_file_and_document_chunks`.
- [ ] Still verify retrieval denial for stale references and retry/observable state when filesystem unlink fails; file unlink currently happens after DB commit and a non-`FileNotFoundError` `OSError` is tolerated for later bounded cleanup, whose worker is not yet verified.
- [ ] Verify MemorySpace document delete when filesystem unlink raises `OSError`; DB rows/chunks and file cleanup must converge with observable retry or an explicit retained-file state.
- [ ] Restart the backend during document upload/indexing and prove durable status recovery or cleanup for orphan files/chunks. `_process_document_async` is a process task, not evidence of durable job recovery.
- [x] MySQL regressions verify list cleanup is owner-scoped and search cleanup is scoped to both owner and Agent; an expired row owned by another user survives. Tests: `test_list_memory_expiry_cleanup_does_not_delete_another_owners_rows`, `test_search_memory_expiry_cleanup_is_scoped_to_caller_and_agent`.
- [ ] Still test domain isolation, bounded request-triggered cleanup, and eventual cleanup under a large expired-row set.
- [ ] Do not describe `KnowledgeSource` connector probe as ingestion: verify each declared source type has a real content sync/index path before promising it. Current source audit found uploaded local-file extraction/chunking; MySQL/Postgres connection checks and HTTP/Redis probes alone do not establish imported searchable content. Label substring/SQL LIKE retrieval as keyword search, not vector/embedding semantics.

These are source-derived acceptance gaps, not claims that a data leak or orphan has been reproduced. Run database/file-state probes in a disposable MySQL schema and temporary storage root, never against user data; record outcomes in T18/DEV before closing the extension gates.
