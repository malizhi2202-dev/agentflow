# Project CLI output fields and table — 2026-11-30

## Fixed source contract

Mutica is pinned at `757732a205239357e8893ffbf20b8cb465bc1a83` (recorded in `T09-CLI-PROJECT-SIGNOFF-2026-11-29.md`). `runProjectList` extracts the API `projects` array, prints that array for JSON and drops the API's top-level `total`. Its default table uses `ID`, `TITLE`, `STATUS`, `LEAD`, and `CREATED`; lead values are type-prefixed and the timestamp is reduced to a calendar date. The Mutica API rows include `issue_count`, `done_count`, and `resource_count`.

AgentFlow's API also returns `{projects, total}`, but its CLI had emitted raw rows, so JSON `status` meant runtime status even though `--status` filters `planning_status`. Its table displayed only `ID/NAME/STATUS`, omitted lead and creation date, and showed the runtime status.

## Change

- JSON remains a top-level project array; API `total` is not copied into CLI output.
- Add Mutica-facing aliases: `title` from `name`, `status` from `planning_status`, `lead_type` from `lead_kind`, and `resource_count` from the existing `resources` array.
- Preserve original AgentFlow fields. When a planning status exists, move the old runtime value to `runtime_status` before setting the CLI-facing `status` to the planning lifecycle.
- Default table now prints `ID  TITLE  STATUS  LEAD  CREATED`; status is the planning lifecycle, lead includes its type and display name, and `created_at` is shown as a date.
- No API, UI, visibility, or ordering change in this batch. Numeric AgentFlow IDs remain numeric.

## Acceptance

- RED: `ProjectCliTests.test_list_output_matches_mutica_cli_fields_and_table_columns` failed because the CLI row lacked `title` and surfaced the runtime value as `status`. Adding count and typed-lead assertions exposed two further gaps before the fix.
- GREEN: the fake HTTP server provided two complete AgentFlow project rows and deliberately returned `total=99`; the real CLI emitted exactly two JSON rows, mapped lifecycle/runtime fields correctly, included resource counts, and printed all Mutica table columns with typed lead and date.
- AgentFlow project CLI suite: **20/20 passed**, 15.532 seconds.
- Real CLI→Uvicorn→disposable MySQL status/filter/order case: **1/1 passed**, 13.443 seconds; verifies `status == planning_status`, runtime status retained separately, sort order, typed lead/date, and all five filters.
- Real CLI→Uvicorn→disposable MySQL visibility/redaction case: **1/1 passed**, 12.745 seconds; verifies the JSON alias mapping still omits sensitive fields for public readers.

## Remaining gaps

- Mutica supplies `issue_count` and `done_count`; AgentFlow has no direct project-row equivalent. Counting WorkItems requires defining which status-catalog values are terminal and applying task ACL visibility so a public project reader does not learn hidden-task counts. Queue `PROJ-CLI-LIST-TASK-COUNTS-01` for that separate contract.
- Mutica project IDs are UUIDs while AgentFlow project IDs are integers. This identifier-model difference remains for crosswalk adjudication.
- The shared API `total` is not part of either CLI JSON result, so there is no CLI total-count mismatch.
- No T09 leaf/count or project CLI action signoff changed; formal project CLI signoff remains **0/10**. Browser, deployment and T19 gates were not run.
