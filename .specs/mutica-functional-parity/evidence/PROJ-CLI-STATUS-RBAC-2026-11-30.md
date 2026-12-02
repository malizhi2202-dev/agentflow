# Project CLI planning status and scoped write authorization (2026-11-30)

## Root cause

PAT authentication correctly downgrades an account's role and intersects its rights with the token's explicit scopes. An identity-only admin PAT therefore must not inherit the browser session's admin bypass. The project write routes were checking only `project.owner_id` or the literal `admin` role, however, so even an admin PAT explicitly scoped to `project:write` received 404 for project configuration/resource writes.

## Change

- Added `_can_write_project`: the project owner may write their project; otherwise the current request must pass `has_permission(user, "project:write")`. Since PAT requests carry their intersected scopes as `custom_permissions`, a scoped PAT receives only that explicit grant.
- Applied this check to project configuration updates and the shared managed-project gate used by Git/local-directory resource add, update, and remove routes. It remains workspace-scoped by the selected workspace context.
- The same scope does not grant project member administration or owner transfer; those endpoints retain their existing narrower owner/admin checks. An empty-scope admin PAT remains unable to use the global admin bypass.

## Evidence

- Disposable MySQL `ProjectResourceApiTests.test_project_cli_status_lifecycle_is_separate_from_runtime_status_and_scoped`: **1/1**, OK. Through a real CLI subprocess and Uvicorn app, the project owner cycles through all five planning states; each response and MySQL readback shows runtime `status=pending` unchanged. List filters include only the matching planning status. Invalid status exits at CLI parsing. A project member's identity-only PAT is denied status and resource add; an admin identity-only PAT is denied; the same admin with explicit `project:write` can update status and add a Git resource, which is read back from MySQL.
- Existing owner resource CRUD and public-viewer denial regressions: `test_owner_can_manage_repo_resources_and_project_detail_returns_them` and `test_public_project_does_not_grant_repo_resource_mutation`, **2/2**, OK.
- Project CLI invalid-date atomicity: `test_project_cli_update_invalid_date_rolls_back_other_fields`, **1/1**, OK. A valid title plus invalid date returns HTTP 400; a fresh read confirms the name and date fields remain unchanged.
- Related project planning API regressions for all allowed states/runtime-status independence and invalid dates/enums: **2/2**, OK.
- Changed Python files compile; scoped diff and added-evidence whitespace checks pass. `python3 scripts/check_mutica_acceptance_ledger.py` remains **80 unique leaves**, with **67 partial / 6 unassessed / 5 verified aligned / 2 verified intentional difference**.

## Acceptance boundary

This closes the `project:write`-scope denial for project configuration and project resource writes, and directly verifies the `project status` CLI behavior described above. It does not sign off all project CLI commands or any PRO leaf; full `T09-CLI-PROJECT-SIGNOFF` remains **0/10**. Remaining action-level gaps include the public-viewer status denial tuple, update lead set/clear and no-op behavior, executor/daemon ID difference adjudication, and project delete event/in-flight failure semantics. Mutica Go tests and T19 offline/online browser/deployment gates were not run.

## Reproduction

```sh
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' PYTHONPATH=backend \
  python3 scripts/run_backend_mysql_tests.py -m unittest \
  tests.test_project_resources.ProjectResourceApiTests.test_project_cli_status_lifecycle_is_separate_from_runtime_status_and_scoped \
  tests.test_project_resources.ProjectResourceApiTests.test_project_cli_update_invalid_date_rolls_back_other_fields \
  tests.test_project_planning.ProjectPlanningApiTests.test_planning_lifecycle_updates_and_unset_dates_preserve_runtime_state \
  tests.test_project_planning.ProjectPlanningApiTests.test_invalid_planning_values_and_calendar_dates_are_rejected -v
```
