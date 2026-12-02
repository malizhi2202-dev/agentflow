# Project CLI delete view-preference scope — 2026-11-30

## Scope

Verify project deletion clears the deleted project's saved task-view preference without erasing the user's unrelated preferences.

## Evidence

- Disposable MySQL fixture created four Alice preference rows: the target project's scope, another project's scope, workspace scope, and personal (`my`) scope.
- Alice invoked the real CLI `project delete <id>` using an identity-only PAT through local Uvicorn/FastAPI.
- CLI returned success. A fresh DB read found the target project preference removed; the other project's, workspace, and personal preference JSON remained byte-for-byte unchanged.
- Command: `AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python3 scripts/run_backend_mysql_tests.py -m unittest tests.test_project_resources.ProjectResourceApiTests.test_project_cli_delete_clears_only_deleted_project_view_preferences -v` — **1/1 passed**, 13.658 seconds.

The fixed Mutica delete handler clears project-scoped saved views. The tested AgentFlow behavior matches that scope while retaining user preferences for other scopes.

## Residuals

This closes only the project-view persistence tuple. Project `project:deleted` event parity, project-member denial status (404 vs Mutica 403), and full project CLI/T09 signoff remain open. No T09 leaf or count changes.
