# Project CLI list empty result — 2026-11-30

## Contract

Mutica's `project list --output json` prints an empty projects array when the workspace has no projects. Its table keeps the normal column header and contains no data rows. AgentFlow CLI should preserve that consumer contract and must not make a task-count request when no projects exist.

## Acceptance

- Added `ProjectCliTests.test_list_empty_response_is_stable_in_json_and_table_modes` with a fake HTTP server returning `{"projects": [], "total": 0}`.
- JSON mode returns `[]`; table mode returns only `ID  TITLE  STATUS  LEAD  CREATED` plus newline.
- Both calls send the configured bearer token and selected workspace ID; neither performs a task-count request.
- Command: `PYTHONPATH=backend python3 -m unittest backend.tests.test_agentflow_cli_project.ProjectCliTests.test_list_empty_response_is_stable_in_json_and_table_modes -v`
- Result: **1/1 passed**, 1.014 seconds.
- Changed test module compiles; scoped diff and acceptance-ledger checks are recorded in the final batch checks.

No production code changed. This is one list-action tuple, not a T09 leaf promotion or T19 gate.
