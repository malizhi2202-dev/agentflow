# Project CLI get JSON/table fields — 2026-11-30

## Fixed Mutica contract

At pinned Mutica SHA `757732a205239357e8893ffbf20b8cb465bc1a83`, `ProjectResponse` includes `id`, `workspace_id`, `title`, `description`, `icon`, planning `status`, `priority`, `lead_type/lead_id`, dates, timestamps, `issue_count`, `done_count`, and `resource_count`. The CLI JSON returns that object. Table mode prints `ID/TITLE/STATUS/LEAD/DESCRIPTION`; when resources are attached, it writes a resource-list breadcrumb to stderr so JSON stdout remains parseable.

## AgentFlow CLI changes

- JSON reuses `_project_cli_row`: `title` aliases `name`, `status` maps to `planning_status`, runtime status is preserved as `runtime_status`, `lead_type` aliases `lead_kind`, and `resource_count` derives from the detail's `resources` array.
- JSON adds `issue_count/done_count` from the shared paged `project_status` group query, preserving its caller-visible task ACL and `done/closed` catalog semantics. Table mode does not make the count query.
- Table mode now prints `ID/TITLE/STATUS/LEAD/DESCRIPTION`, uses planning status, and displays a typed lead name/ID. A resource breadcrumb goes to stderr and leaves JSON stdout parseable.
- AgentFlow-specific fields such as `resources`, `memory_space`, `visibility`, requirement data, and native references remain in JSON. This is an additive AgentFlow detail contract, so byte-for-byte/key-set equality with Mutica is not claimed. Numeric IDs and ACL-filtered task counts remain documented model differences.

## RED/GREEN and verification

- RED: new fake CLI cases failed because JSON lacked Mutica aliases/counts and table mode emitted only `ID/NAME/STATUS`. The first implementation then exposed a status-source bug: table output used runtime `status`; it now uses the mapped planning status.
- Fake CLI tests cover title/status/runtime/lead/resource/task count fields, pagination request shape, resource breadcrumb on stderr, and exact table columns/lead display.
- `PYTHONPATH=backend python3 -m unittest backend.tests.test_agentflow_cli_project -v`: **25/25 passed**, 19.421 seconds.
- Real MySQL CLI→Uvicorn→FastAPI `test_project_cli_get_admin_pat_respects_private_visibility_and_hides_missing_ids`: **1/1 passed**, 13.358 seconds; verifies public detail redaction and the new mapped detail fields with live API data.
- Real MySQL CLI `test_project_cli_list_task_counts_follow_terminal_status_and_task_acl`: **1/1 passed**, 12.596 seconds; now exercises both project list and detail counts for owner and public reader. Detail returned owner `(3,2)` and public reader `(1,0)`, excluding the hidden task.

## Boundaries

- No T09 leaf/count change; project CLI action signoff remains **0/10**. Exact raw JSON key-set equivalence, ID model, visibility scope, and remaining action role/error matrices are not signed off.
- Mutica Go tests, browser, deployment health and T19 gates were not run.
