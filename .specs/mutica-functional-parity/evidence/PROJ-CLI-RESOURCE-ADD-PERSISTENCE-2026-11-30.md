# Project resource add persistence — 2026-11-30

## Acceptance evidence

- Added a MySQL/API test that creates a Git repository and a local-directory resource, then reads both through a new SQLAlchemy session. The independent read confirms committed metadata including `created_by`, label, position, repository ref/default branch, executor and execution mode.
- The test uses a valid remote Git URL but does not fetch it. A configured local path is confirmed absent before the API request, after the request, and after fresh-session readback.
- Added a real `agentflow_cli.py` → local Uvicorn/FastAPI → disposable MySQL case for `project resource add --type local_directory`. The CLI result and a distinct SQLAlchemy session both return the expected path/executor/mode/label/creator metadata; the configured path remains absent.
- Reused the existing `test_project_cli_all_ten_actions_round_trip_through_live_api_and_mysql` evidence for CLI Git-repository add/list/update/remove; that broad happy-path test was not rerun.
- Focused disposable-MySQL verification: **2/2 passed** in 13.550 seconds. No production code changed.

## Side-effect boundary

Source review of `api_add_project_resource` and `_add_local_directory_resource` confirms that add validates the submitted metadata, creates a `ProjectResource` row and commits it. The add route contains no Git clone/checkout call or local directory creation. The local-directory test directly proves the configured path remains absent. The test did not instrument outbound sockets, so it does not claim a network-level observation beyond the route source review.

This closes the creator-attribution/fresh-session-readback and local-path-noncreation tuple only. It does not sign off Mutica's generic resource-reference model against AgentFlow's two resource types, daemon ID against owner-bound executor semantics, exact Mutica error parity, the full CLI action, or T09. Project CLI formal signoff remains **0/10**; no T09 leaf/count changed.
