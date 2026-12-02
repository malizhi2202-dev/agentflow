# Project resource configuration change and in-flight runs — 2026-11-30

## Contract under test

A valid repository execution-setting change invalidates runs that depend on that resource. Queued work is cancelled before it starts; an already-running task remains running until the executor observes its stop request, while its partial output is retained.

## Evidence and verification

- Reused `ProjectResourceApiTests.test_resource_configuration_change_cancels_queued_remote_run`: changing the repository ref cancels a queued remote run and records the resource-change reason.
- Added `ProjectResourceApiTests.test_resource_configuration_change_requests_stop_for_running_remote_run`: a valid ref change leaves a running run in `running`, sets `cancel_requested_at`, does not set `finished_at`, retains its summary, and writes a warning execution event containing the resource-change reason.
- Focused disposable-MySQL/API run: **1/1 passed** (11.831 seconds). Existing resource-removal heartbeat/cancel evidence was reused; no production code changed.

## Boundary

The verified behavior is AgentFlow's queue-fencing safety contract around resource changes. The full Mutica lifecycle/event comparison and local-directory configuration changes remain open. This evidence does not cover DB commit failure or same-value updates; no T09 leaf status changed and project CLI action signoff remains **0/10**.
