# Project CLI durable memory-file cleanup — 2026-11-30

## Scope

Reuse the existing workspace upload cleanup ledger and worker when deleting a project that owns memory documents. No new table or migration is introduced.

## Implementation

- Project deletion records every `(memory_space_id, file_path)` in `WorkspaceFileCleanup` before removing the project graph. The cleanup intent and project/document database deletions commit in the same transaction.
- After the commit, the route asks the existing `process_pending_cleanup` service to attempt a bounded immediate cleanup. An `OSError` is retained on the pending row; the existing startup worker retries pending paths.
- A later successful cleanup removes the file and its intent row. The path guard stays in `workspace_file_cleanup._remove_upload`.

## Verification

- RED before implementation: `test_project_cli_delete_retries_memory_unlink_via_durable_cleanup_intent` failed because no cleanup intent existed after the simulated unlink error (`NoResultFound`).
- GREEN: `AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python3 scripts/run_backend_mysql_tests.py -m unittest tests.test_project_resources.ProjectResourceApiTests.test_project_cli_delete_retries_memory_unlink_via_durable_cleanup_intent -v` — **1/1 passed**, 11.111 seconds. The real CLI deletion committed project/MemorySpace/document removal, kept the failed path as `pending` with one recorded attempt, and a subsequent `process_pending_cleanup` pass removed the file and intent.
- Normal-path regression: `AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python3 scripts/run_backend_mysql_tests.py -m unittest tests.test_project_resources.ProjectResourceApiTests.test_project_cli_delete_retains_history_and_cleans_project_data -v` — **1/1 passed**, 12.808 seconds. This directly affected frozen case was rerun once because the cleanup implementation changed.
- The first normal-path run exposed a fixture mismatch: it replaced the route's upload root but not `config.MEMORY_UPLOAD_ROOT`, which the shared worker reads. The fixture now points both to the same temporary root; the rerun passed.

The new CLI test invokes the cleanup service's worker function for the retry assertion. It does not start or verify the production background loop; T19 deployment health remains responsible for worker startup.

## Residuals

No T09 leaf or count changes. Project CLI action signoff remains 0/10. Project-member denial status, project-view preference behavior, and `project:deleted` event parity remain separate open tuples.
