# Project CLI update atomicity acceptance tuple (2026-11-30)

## Scope

Verify one unresolved `project update` failure tuple through the real AgentFlow CLI, HTTP server, and disposable MySQL: when a patch contains a valid title change and an invalid calendar date, the command fails and neither field is persisted.

## Evidence

- Added `ProjectResourceApiTests.test_project_cli_update_invalid_date_rolls_back_other_fields` in `backend/tests/test_project_resources.py`.
- The test starts the production FastAPI application with Uvicorn, creates an identity-only Alice PAT, and invokes `scripts/agentflow_cli.py project update <id> --title "must not persist" --due-date 2026-02-30 --output json` as a subprocess.
- Result: disposable-MySQL test **1/1**, OK. CLI exits 1 with HTTP 400; a fresh SQLAlchemy read confirms project name, `start_date`, and `due_date` all match their pre-request values. The invalid later field therefore does not leave the earlier valid field partially persisted.
- Fixed Mutica baseline source remains commit `757732a205239357e8893ffbf20b8cb465bc1a83`. `server/internal/handler/project.go::UpdateProject` validates a present date before calling `UpdateProject` persistence, which is consistent with the error/no-partial-write behavior. This is source comparison; Mutica Go tests were not run.

## Acceptance boundary

This evidence closes only the invalid-date atomicity tuple and does not itself promote a PRO/T09 leaf. At the time this tuple was recorded, the project CLI action count was **0/10**. The later consolidated [`project update` action sign-off](PROJ-CLI-UPDATE-ACTION-SIGNOFF-2026-11-30.md) resolves the full update matrix; reuse this result unless the date-validation contract changes.

## Reproduction

```sh
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' PYTHONPATH=backend \
  python3 scripts/run_backend_mysql_tests.py -m unittest \
  tests.test_project_resources.ProjectResourceApiTests.test_project_cli_update_invalid_date_rolls_back_other_fields -v
```
