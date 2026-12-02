# Project CLI lead and execution-context verification (2026-11-30)

## Scope

Close the `project update` lead assignment/clear tuple and prove that a description updated through the real CLI is visible to the task/chat execution context. This is a bounded follow-up to the project update/status/RBAC batch; it does not repeat the ten-action happy path or sign off the project action.

## Contract comparison

- The fixed Mutica source is `757732a205239357e8893ffbf20b8cb465bc1a83`. `runProjectUpdate` resolves the `--lead` value against workspace members and Agents, then writes `lead_type`/`lead_id`. Its update flags do not expose an explicit clear-lead option; a blank lead is rejected by the shared assignee resolver.
- AgentFlow exposes typed identifiers (`user:<id>`, `member:<id>`, `agent:<id>`, `team:<id>`). The CLI now maps the documented `user:<id>` alias to the API's persisted `member` kind. It also accepts `member:<id>` directly.
- `--clear-lead` is an AgentFlow CLI extension for the existing API's explicit null-pair behavior. Using it with `--lead` is rejected before any request. AgentFlow still does not resolve untyped display names like Mutica; name resolution remains a documented parity gap, and team leads are an AgentFlow extension.

## Implementation

- `scripts/agentflow_cli.py`: map `user` to `member`; expose `--clear-lead`; send both `lead_kind: null` and `lead_id: null` for clear; reject simultaneous `--lead` and `--clear-lead`.
- `backend/tests/test_agentflow_cli_project.py`: verify request-body mapping, explicit clear, and conflict rejection before network access.
- `backend/tests/test_project_resources.py`: real CLI subprocess through local Uvicorn/FastAPI and disposable MySQL assigns `user:alice`, updates the project description, reads it back from MySQL and `_project_context`, then clears both lead fields and verifies persistence.

## Verification

- `PYTHONPATH=backend python3 -m unittest tests.test_agentflow_cli_project -v`: **12/12 passed**.
- Disposable MySQL live CLI tests `test_project_cli_update_lead_and_execution_context_round_trip`, `test_project_cli_update_invalid_date_rolls_back_other_fields`, and `test_project_cli_status_lifecycle_is_separate_from_runtime_status_and_scoped`: **3/3 passed**. The latter two were rerun because the CLI update request builder changed in this batch.
- This is source comparison for the Mutica contract; Mutica Go tests were not run.

## Disposition and remaining work

- The lead alias, clear operation, and CLI-updated execution description now have direct evidence.
- The explicit clear flag is an AgentFlow extension, not a Mutica feature. At the time of this evidence, the user/member and Agent display-name resolver difference remained open; it is addressed by the follow-up below.
- Still open for `project update`: public-viewer denial, role/scope matrix outside the tested owner/member/admin-PAT tuples, empty-versus-omitted and no-op behavior, audit/event/timestamp semantics, concurrent update behavior, and description changes while a run is already executing.
- Full project CLI action signoff remains **0/10**. No T09 leaf state changes from this tuple batch alone.

## 2026-11-30 display-name resolver follow-up

The follow-up [project CLI lead-name evidence](PROJ-CLI-LEAD-NAME-2026-11-30.md) implements member and visible-Agent name resolution for both project create and update. Focused fake-server tests pass **18/18** and the real CLI→Uvicorn→MySQL update round-trip passes **1/1**. This supersedes only the typed-ID-only resolver limitation above. Mutica's member email alias is still unavailable through AgentFlow's workspace-member endpoint, and the Agent lookup uses the current visibility-filtered API rather than a workspace-filtered query. Project action signoff remains **0/10**; no leaf status changed.
