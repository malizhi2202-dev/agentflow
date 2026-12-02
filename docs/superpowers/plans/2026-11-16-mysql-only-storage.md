# MySQL-only Storage Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remove SQLite as a runtime, migration, test, and acceptance backend; use MySQL only.

**Architecture:** Fail fast unless the application URL is MySQL, remove the unused storage backend selector, and make migrations MySQL-only. Run tests and E2E flows in a random disposable MySQL schema, converting test fixtures and migration tests to that authoritative engine.

**Tech Stack:** Python 3.10, SQLAlchemy, PyMySQL, FastAPI, MySQL 8, unittest, Playwright.

**Spec:** `docs/superpowers/specs/2026-11-16-mysql-only-storage-design.md`

## Global Constraints

- MySQL is the only supported database.
- Tests create/use/drop only a random `af_test_*` schema; never truncate the application database.
- Do not expose database credentials in output, docs, artifacts, or test failures.
- Preserve API behavior and existing MySQL data/schema.

## Review Focus

- Missing/non-MySQL runtime URLs must fail before startup; test both invalid configurations.
- Test runner must refuse a live/non-`af_test_*` target and always drop only the schema it created.
- MySQL foreign keys and repeatable-read visibility must be exercised rather than assumed from SQLite.
- Migration rollback and idempotency must preserve legacy MySQL rows and native JSON/TEXT values.
- Concurrent tests must not share/reset a test schema; ensure the documented runner remains process-isolated.

---

### Task 1: Enforce MySQL runtime and test harness

**Files:**
- Modify: `backend/database.py`
- Modify: `backend/tests/_auth_harness.py`
- Create: `backend/tests/_mysql_harness.py`
- Create: `scripts/run_backend_mysql_tests.py`
- Test: `backend/tests/test_database_config.py`

- [x] Write a failing subprocess test for missing/SQLite URLs.
- [x] Make runtime configuration require MySQL and remove SQLite WAL setup.
- [x] Validate the runner refuses non-MySQL and live schema names, and cleans its own schema.
- [x] Convert common AuthHarness fixtures to the disposable MySQL schema; run auth/decision API suites.

### Task 2: Convert direct ORM tests to MySQL fixtures

**Files:**
- Modify all `backend/tests/*.py` that create `sqlite://` engines.
- Modify: `backend/tests/_chat_database.py`

- [x] Convert direct test engines to the shared disposable MySQL fixture.
- [x] Preserve per-test isolation with complete table truncation and fresh sessions.
- [x] Run the converted test files and record/fix actual MySQL behavior differences.

### Task 3: Replace SQLite migration tests with MySQL migration integration tests

**Files:**
- Modify: `backend/tests/test_migrations.py`
- Modify: `backend/tests/test_migrations_discipline.py`
- Modify SQLite migration tests in other backend test files.

- [x] Exercise migration idempotency, rollback, partial failure, schema indexes, foreign keys, and preserved rows on MySQL.
- [x] Remove SQLite-only assertions such as `sqlite_master`, PRAGMA, and sqlite3-specific exception types.
- [x] Run the full migration test suite against the disposable MySQL schema.

### Task 4: Remove second storage implementation and SQLite migration paths

**Files:**
- Modify: `backend/migrations.py`
- Modify: `backend/models/teams.py`
- Modify: `backend/services/cluster_store.py`
- Modify: `backend/services/runtime_registry.py`
- Delete: unused `backend/storage/` backends after import audit.

- [x] Remove dialect branches and SQLite helper functions; migration API accepts MySQL only.
- [x] Remove stale dual-store comments and conversions that exist only for SQLite behavior.
- [x] Confirm no production imports or configuration paths mention SQLite storage.

### Task 5: Convert E2E and deployment documentation

**Files:**
- Modify: `scripts/e2e/*.py` that create SQLite files.
- Modify: database setup/test documentation and env examples.

- [x] Make each acceptance runner use the disposable MySQL helper and keep existing separate user-facing app data untouched.
- [x] Finish the runtime tools and project executor acceptance matrix against MySQL. Browser, full functional DSh/Codex, scene, and automation acceptance have passed; details are recorded below.
- [x] Remove SQLite setup guidance and document the required MySQL URL/test privileges.

### Task 6: Full verification and runtime validation

- [x] Full MySQL backend suite: 1172 tests passed (`-W error::DeprecationWarning -W always::ResourceWarning`, 1610.189s; includes executor heartbeat regressions).
- [x] Frontend suite 41 files / 356 tests, typecheck, production build, `compileall`, and `git diff --check` passed.
- [x] Restarted the existing backend after tests; service active, `/api/health` returned `consistent=true, issues=[]`, frontend `/` returned HTTP 200.
- [x] Record coverage and remaining product gaps without claiming complete Mutica parity prematurely.

### MySQL-only verification update (2026-11-16)

- Focused MySQL regression: 61 tests passed, including auth-session cleanup and queue/migration regressions.
- `test_cluster_lease`: 5 tests passed after fixing the missing `os` import found by full discovery.
- MySQL disposable-schema E2E passed for chat queue restart, scene offline resume, and automation offline resume.
- `compileall`, `git diff --check`, and the SQLite implementation scan passed; the only runtime-code mention is the test runner's explicit rejection of SQLite URLs.
- Follow-up after the final scene/database snapshot fix: full MySQL backend suite **1169/1169 passed**. `test_database_config` **2/2 passed** (missing URL and SQLite URL both fail fast). Added `PyMySQL>=1.1.0` to backend requirements so the sole supported database driver is installed explicitly.
- The functional acceptance HTTP window now exceeds the CLI deadline and writes per-check progress to runtime-specific reports. Real Codex and real DSh each passed **15/15** against separate disposable MySQL schemas; both include scene invocation, project memory entry/document reads, live privacy revocation, user session isolation, task dispatch/reply, team leader wakeup, parent synthesis, native project creation and live Agent revocation. The earlier 180-second Codex client timeout is resolved.
- Re-ran `compileall` and `git diff --check`; source scan finds no SQLite engine/storage path. The only SQLite references in executable source are the intentional URL-rejection guard/test.
- Restarted `agentflow-backend.service`; it is active on MySQL. Health returned `consistent=true, issues=[]`; frontend root returned HTTP 200.

### Follow-up MySQL acceptance (2026-11-17)

- Runtime-tool MySQL matrix passed for both DSh and Codex: caller-scoped `list_projects`, approval-gated `call_mcp_tool`, live permission revocation/cancellation, and caller-authorized `create_project`. Deterministic claim-race, offline-claim, and resource-revocation scenarios passed for both runtimes.
- Project executor acceptance passed: local directory in-place/worktree modes on DSh and Codex (4/4), GitHub worktree on both (2/2), and two GitHub repositories in one task on both (2/2). Upstream repositories stayed unchanged and worktrees were cleaned after success.
- Multi-repository acceptance exposed missing lease renewal during Git clone/fetch. Git preparation now polls the heartbeat and cancels the subprocess group when cancellation arrives; targeted executor/workspace tests passed (43/43), and the DSh/Codex multi-repository cases passed after the fix.
- MySQL daemon cancellation/crash/retry acceptance passed: cancellation diff persisted, explicit retry reused the same branch, daemon crash recovery expired the old lease, internal workspace checkpoints stayed hidden from task logs, and retry waited for an orphan CLI lock before resuming the dirty branch.
- Final full backend MySQL suite after the executor change: **1172/1172 passed** in 1610.189s with deprecation warnings treated as errors and resource warnings enabled. `compileall`, `git diff --check`, backend health (`consistent=true, issues=[]`), and frontend HTTP 200 passed.

### MySQL-only verification update (2026-11-17)

- Re-ran the complete backend suite against a new disposable MySQL schema with deprecation warnings treated as errors and resource warnings enabled: **1215/1215 passed** in 1789.570s. The runner exited successfully and dropped its temporary schema.
- Frontend suite: **41 files / 362 tests passed**; production Vite build and TypeScript typecheck passed. `git diff --check` passed.
- Production-source scan found no SQLite implementation or configuration path. Remaining SQLite mentions only assert that non-MySQL URLs are rejected by the application and test runner.
