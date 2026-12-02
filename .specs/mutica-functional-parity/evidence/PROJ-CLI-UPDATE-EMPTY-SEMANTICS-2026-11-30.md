# Project CLI explicit-empty update semantics (2026-11-30)

## Scope

Compare explicitly empty `project update` fields with the fixed Mutica CLI/server contract and verify them through the real AgentFlow CLI, API and MySQL. Omitted fields and the wider update action matrix are outside this slice.

## Fixed-source contract

- Baseline Mutica source: `757732a205239357e8893ffbf20b8cb465bc1a83`.
- `server/cmd/multica/cmd_project.go::runProjectUpdate` uses Cobra `Changed()` for description, icon, start date and due date. An explicitly supplied empty value is sent; an omitted flag is absent.
- `server/internal/handler/project.go::UpdateProject` preserves an explicit empty description/icon as an empty string. An empty or null date clears that date to SQL `NULL`; an absent date preserves its current value.
- Mutica's project CLI has no `--clear-lead` flag. AgentFlow's `--clear-lead` is a documented extension, with its real CLI persistence proof in [lead and execution-context evidence](PROJ-CLI-LEAD-CONTEXT-2026-11-30.md).

## Implementation and verification

- Added `ProjectResourceApiTests.test_project_cli_update_explicit_empty_fields_match_mutica`: seed nonempty description, icon and dates; invoke the real CLI with all four explicit empty flags; verify CLI response and fresh MySQL readback.
- RED: before the fix, the real CLI/API response returned `null` for empty description (the focused acceptance failed at that assertion).
- GREEN: the live CLI → Uvicorn/FastAPI → disposable MySQL test passed **1/1** in **18.010 s**. Description and icon now remain `""`; start and due dates clear to `null` in both response and database.
- The route helper keeps its prior empty-to-null behavior for project creation; only update calls preserve explicitly empty text. Omitted fields remain untouched by the existing key-presence update path.
- Reproduction: `AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' PYTHONPATH=backend python3 scripts/run_backend_mysql_tests.py -m unittest tests.test_project_resources.ProjectResourceApiTests.test_project_cli_update_explicit_empty_fields_match_mutica -v`.

## Acceptance boundary

The explicit-empty text/date tuple is aligned and is included in the later [`project update` action sign-off](PROJ-CLI-UPDATE-ACTION-SIGNOFF-2026-11-30.md). The open items named when this slice was first recorded were subsequently verified or adjudicated there. This tuple alone does not promote a T09 leaf. Reuse the evidence above; do not rerun it without a relevant code or contract change.
