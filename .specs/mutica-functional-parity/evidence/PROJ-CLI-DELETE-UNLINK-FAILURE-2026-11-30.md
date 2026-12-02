# Project CLI delete unlink-failure behavior — 2026-11-30

## Scope

Characterize project deletion when memory-file cleanup fails after the database transaction commits. This records the existing behavior and does not count as a successful file-cleanup acceptance.

## Acceptance path and result

- Fixture: disposable MySQL; Alice owns the target project, its MemorySpace, and an indexed `MemorySpaceDocument` backed by a real temporary file.
- Injected failure: the HTTP server's `_remove_memory_document_file` raises `OSError` after project deletion commits.
- Real CLI result: `project delete <id>` returns exit code 0 and reports success.
- Database result: Project, MemorySpace, and MemorySpaceDocument rows are gone.
- Filesystem/recovery result: the file remains, and there is no `WorkspaceFileCleanup` intent for that memory-space/path. This is an orphan with no retry record through the project delete path.
- Final command: `AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python3 scripts/run_backend_mysql_tests.py -m unittest tests.test_project_resources.ProjectResourceApiTests.test_project_cli_delete_keeps_committed_rows_when_memory_unlink_fails -v` — **1/1 passed**, 12.598 seconds.

The first test run had a harness-only error because `assert_called_once_with` was invoked on a `unittest.mock._patch` object; the test was corrected to assert on the started mock and the focused test then passed. No product behavior was changed in this characterization batch.

## Finding and next action

The route currently ignores the post-commit unlink failure. Existing `WorkspaceFileCleanup` model/service/migration and background loop already provide durable, retried cleanup for workspace teardown. The next bounded batch will reuse that mechanism for project deletion, write cleanup intents in the same transaction as the project delete, attempt immediate cleanup, and leave failed paths for the existing worker. This avoids adding a second queue or schema.

No T09 leaf or count changes. Project CLI action signoff remains 0/10. Mutica project-view and delete-event parity remain separate residuals.
