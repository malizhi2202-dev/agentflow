# Project resource add typed-ref compatibility — 2026-11-30

## Fixed Mutica contract

At fixed SHA `757732a205239357e8893ffbf20b8cb465bc1a83`, `project resource add --ref` accepts a typed JSON `resource_ref`. For `github_repo`, a non-JSON `--ref` is the checkout branch and merges with `--url`. For `local_directory`, the ref carries `local_path`, `daemon_id`, and optional execution mode/label; shortcut flags include `--local-path` and `--daemon-id`. The current known resource types are `github_repo` and `local_directory`.

## AgentFlow implementation

- `--ref` JSON objects now map the supported Git fields (`url`, `ref`, `default_branch_hint`) to AgentFlow's native API payload. Existing `--url` plus scalar Git branch `--ref` still works.
- Local-directory JSON maps `local_path`, `daemon_id`, `execution_mode`, and optional ref label to the AgentFlow resource payload. The existing `--executor-id` shortcut remains; `--daemon-id` is now an alias for that AgentFlow executor ID.
- `RuntimeExecutor.id` identifies an installation used for authenticated daemon reports and leases. The CLI maps the supplied daemon-style identifier to that ID only at the input boundary; the existing project API still enforces that the executor is active, capable, and owned by the project owner. This does not resolve arbitrary IDs from another AgentFlow/Mutica installation.
- Malformed JSON and non-object JSON refs fail before the add request. The CLI keeps the project's current two-type support; no arbitrary resource type or schema migration was introduced.

## Verification

- TDD RED: the new fake-server CLI case failed on the old implementation (`None.strip()` for typed Git JSON); the `--daemon-id` shortcut was also not recognized.
- TDD GREEN: `PYTHONPATH=backend python3 -m unittest backend.tests.test_agentflow_cli_project -v` — **30/30 passed** (20.418 seconds), including typed Git/local refs, the daemon-ID alias, malformed JSON rejection and the existing scalar Git branch behavior.
- Disposable-MySQL real CLI→Uvicorn→FastAPI test `test_project_cli_add_local_directory_persists_without_creating_configured_path` — **1/1 passed** (11.532 seconds). It created the resource using Mutica-shaped local JSON, read it from a distinct MySQL session, and confirmed the configured filesystem path remained absent.
- `scripts/agentflow_cli.py` changed; no API/database schema changed. The separate project-resource API validators still enforce path syntax and owner/executor/capability checks.

## Boundary

This closes the typed-ref input mapping for the two supported resource types and the local executor-ID naming alias. It does not prove Mutica's arbitrary future resource types, cross-installation daemon-ID translation, exact server/CLI error wording for the full role matrix, resource event parity, or all ten project CLI actions. No T09 leaf/count promotion; project CLI formal signoff remains **0/10**.
