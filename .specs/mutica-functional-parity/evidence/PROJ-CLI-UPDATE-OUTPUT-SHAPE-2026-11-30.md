# Project CLI update output shape (2026-11-30)

## Scope

Align `project update --output json|table` with the fixed Mutica project field names while retaining AgentFlow's separate runtime status.

## Fixed-source contract

- Baseline Mutica source: `757732a205239357e8893ffbf20b8cb465bc1a83`.
- `server/cmd/multica/cmd_project.go::runProjectUpdate` prints JSON from the project API response; table mode uses `ID / TITLE / STATUS`.
- AgentFlow's API uses `name / planning_status` and also has runtime `status`. The CLI must expose Mutica aliases `title / status` without losing native `name / planning_status` or conflating runtime state.

## Implementation and verification

- Added `ProjectCliTests.test_update_output_matches_mutica_project_fields_in_json_and_table`.
- RED: the focused JSON assertion failed because the response had no `title` alias. The table formatter also returned `ID / NAME / STATUS`.
- `project_update` now passes JSON through the existing `_project_cli_row` mapper and prints table headers `ID / TITLE / STATUS`; the mapper moves AgentFlow runtime status to `runtime_status` before presenting planning status as Mutica's `status`.
- Focused fake-server update tests passed **2/2** in **2.688 s**: output mapping and explicit-empty date request preservation. This validates CLI rendering and request translation, not a new server behavior.

## Acceptance boundary

Output aliases/table columns for the update action are aligned. This does not close the full action or promote a T09 leaf. No broad CLI suite, backend suite, browser, deployment or T19 gate was run.
