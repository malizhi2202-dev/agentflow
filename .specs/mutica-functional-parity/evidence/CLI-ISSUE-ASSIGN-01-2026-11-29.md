# CLI-ISSUE-ASSIGN-01 result

**Date/time:** 2026-11-29 Asia/Shanghai  
**Bounded disposition:** Accepted for the named CLI/API slice. This does not sign off `ISS-02`, the Mutica issue CLI family, T09, or the full delivery goal.

## Implemented behavior

- Added `agentflow_cli.py issue assign <task_id>` with `--to`, `--to-id`, `--unassign`, `--no-start`, `--expected-revision`, `--workspace-id`, and JSON/table output.
- Resolves visible workspace members, Agents, and active Teams by exact ID/name, then unique partial name; type-qualified names support `@member:`, `@agent:`, `@team:` and the compatibility alias `@squad:`. Ambiguous matches fail before the assignment write.
- Uses the caller's PAT and explicit workspace header for directory and task requests. The task API remains the authority for task visibility, actor scope, role checks, revision checks, and dispatch.
- Unassignment writes both assignee fields as null. `--no-start` maps to `start:false` and persists assignment without run admission. Default Agent assignment queues one run when the task is accepted; Team assignment creates/queues one Leader child run.
- A stale revision or invisible task is rejected without changing the task or creating a run. HTTP error response bodies are closed; the user-facing 401 message does not echo the PAT.
- Added CLI examples to `README.md`.

## Verification

The first CLI contract run was a witnessed RED: three subprocess tests failed because the `issue` root was not registered (`argparse: invalid choice: 'issue'`). After implementation and a targeted correction for exact-name precedence and the Agent directory query string, the focused CLI module passed 5/5.

Final combined command:

```bash
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' \
python3 scripts/run_backend_mysql_tests.py -m unittest \
  tests.test_agentflow_cli_issue \
  tests.test_agentflow_cli_issue_mysql \
  tests.test_v25_assign_run.TestRunFromAssignment.test_explicit_parked_assignment_does_not_queue_run \
  tests.test_v25_assign_run.TestRunFromAssignment.test_assignment_automatically_queues_accepted_task \
  tests.test_v25_assign_run.TestAssignStartRoute.test_explicit_parked_assign_registers_only \
  tests.test_task_revision.TaskRevisionApiTests.test_task_revision_starts_at_one_and_advances_on_each_mutation_path \
  tests.test_teams.TestTeamRoutes.test_owner_team_assignment_queues_one_leader_run -v
```

Result: **14/14 passed** in 31.4 seconds on a disposable MySQL schema. The cases verify CLI request/auth/workspace contract, missing/invalid workspace, directory outage, ambiguity, explicit unassignment, no-start, default queue admission, Team Leader dispatch, stale revision, cross-owner task denial, and error token redaction. The MySQL bridge uses authenticated FastAPI `TestClient` and inspects persisted task/run rows; the CLI subprocess tests use a local HTTP server.

Static checks passed: `python3 -m py_compile scripts/agentflow_cli.py backend/tests/test_agentflow_cli_issue.py backend/tests/test_agentflow_cli_issue_mysql.py`; `python3 scripts/agentflow_cli.py issue assign --help`; `git diff --check -- scripts/agentflow_cli.py README.md`.

## Residuals

- The positional task reference currently accepts a numeric task ID only; Mutica also resolves issue identifiers. This remains an explicit gap.
- No live CLI process exchanged a PAT with a separately running Uvicorn deployment in this batch; the local subprocess HTTP tests assert Bearer headers, and the MySQL integration exercises the production command function against the authenticated app.
- No same-fixture differential against Mutica was run, and the full caller/target/status/error matrix is not signed off. This one action remains `0/60` formal issue/task CLI actions accepted until that comparison is performed.
- The T09 `ISS-02` leaf remains `partial evidence`; the global ledger count remains 71 partial / 8 unassessed / 1 verified aligned.
- Full backend/frontend, online/offline browser, real runtime, and deployment gates remain T19 work.
