# Project CLI create output and repository input shape — 2026-11-30

## Fixed Mutica contract

Mutica `project create --output json` returns the project response (`title`, lifecycle `status`, counts, etc.); table mode prints `ID / TITLE / STATUS`. Repeated `--repo` values are trimmed, and empty values are omitted before the create request.

## AgentFlow change

- JSON uses the shared project-row mapping: `title` aliases `name`, `status` maps to `planning_status`, runtime state is retained as `runtime_status`, `lead_type` is available, and `issue_count/done_count` default to zero for a newly created project. Native fields remain present; resource count derives from the bundled resources.
- Table mode uses `ID / TITLE / STATUS` and shows planning status.
- Each repeated repository value is trimmed; empty values are skipped. Non-string values fail locally.

## Verification

- RED: before the change, the new fake-server output test observed JSON `(title=None, status=pending, runtime_status=None, resource_count=None)` and failed before reaching the table assertion. The existing bundle test was then extended with an empty and a padded repository argument; it failed because the CLI sent both verbatim.
- GREEN fake-server tests: `ProjectCliTests.test_create_output_matches_mutica_project_fields_in_json_and_table` and `ProjectCliTests.test_create_maps_title_and_bundles_repeated_repositories` passed **2/2**, 2.043 seconds. The request contained only the two trimmed valid Git refs; JSON aliases/counts and the table header/status matched the expected contract.
- Real CLI/MySQL: `ProjectResourceApiTests.test_project_cli_create_dates_round_trip_and_invalid_date_creates_nothing` passed **1/1**, 21.905 seconds. The created response now asserts Mutica aliases and zero task/resource counts alongside native fields; persisted dates still match, and invalid dates still return 400 without leaving an extra Project or MemorySpace.
- Existing successful ten-action create flow remains frozen; it was not rerun. The additional aliases preserve its native `id/name/planning_status` consumers.

No database schema or API route changed. The output-shape and repeated-repository input tuples are closed for `project create`; no T09 leaf is promoted by this record alone.
