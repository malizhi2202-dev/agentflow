# Local-directory resource changes and running tasks — 2026-11-30

## AgentFlow behavior

Three isolated MySQL/API tests change a local-directory resource while a remote Agent run is already running:

- `test_local_directory_path_change_requests_stop_for_running_remote_run` changes path.
- `test_local_execution_mode_change_requests_stop_for_running_remote_run` changes `in_place` to `worktree` on a worktree-capable executor.
- `test_local_executor_change_requests_stop_for_running_remote_run` reassigns to a second owner-bound capable executor.

Each API request returns 200 and persists its changed field. In every case the run remains `running`, receives `cancel_requested_at`, is not marked finished, retains its partial-output summary, and gets one warning event for the local-directory configuration change. All three disposable-MySQL/API runs passed (**3/3**, 10.456 / 11.686 / 11.322 seconds). Existing local queued-run cancellation evidence was reused; no production code changed.

## Boundary

This proves AgentFlow's running-run behavior for valid path, execution-mode, and executor changes. It does not independently verify Mutica's event/stop semantics or OS filesystem effects; no T09 leaf status changed and project CLI action signoff remains **0/10**.
