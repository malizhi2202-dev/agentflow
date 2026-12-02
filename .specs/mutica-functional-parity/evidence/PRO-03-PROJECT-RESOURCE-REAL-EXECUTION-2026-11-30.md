# PRO-03 project resource real executor acceptance — 2026-11-30

## Scope

Verify that current AgentFlow project resources reach a real Codex executor, a project task completes, and its patch is durably returned for both a Git repository and an executor-bound local directory. This closes only the real-execution slice; it does not exercise attaching the resource through the current browser UI or credential revocation.

## Environment and exact commands

- Disposable MySQL test source: `mysql+pymysql://root@127.0.0.1:3307/mysql` (the harness creates an isolated schema).
- Runtime: actual Codex CLI, model requested and verified as `gpt-6-luna`.
- Git repository mode:

  ```sh
  ACCEPTANCE_RUNTIME=codex ACCEPTANCE_RESOURCE=github_repo AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' PYTHONPATH=backend:scripts python scripts/e2e/run_project_executor_acceptance.py
  ```

- Local directory worktree mode:

  ```sh
  ACCEPTANCE_RUNTIME=codex ACCEPTANCE_RESOURCE=local_directory ACCEPTANCE_EXECUTION_MODE=worktree AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' PYTHONPATH=backend:scripts python scripts/e2e/run_project_executor_acceptance.py
  ```

## Results

Both runs passed with `task_run_status=succeeded`, `runtime=codex`, and `model=gpt-6-luna`.

- Git: `executor_ready=true`; returned branch `agentflow/task-1-task-1-20261130063903785451`; changed file `README`; patch size 154 bytes; `remote_repo_unchanged=true`. Harness checks also confirmed peer patch denial and clean lock/workspace state. Temporary run artifacts: `/tmp/agentflow-project-executor-iri_zwp8`.
- Local directory: `execution_mode=worktree`; returned branch `agentflow/task-1-task-1-20261130064501562002`; changed file `README`; patch size 207 bytes; `local_checkout_unchanged=true`. Temporary run artifacts: `/tmp/agentflow-project-executor-ke71jxdj`.

The Git task wrote only to the isolated acceptance workspace; it did not push to the upstream repository. The local-directory task wrote its patch in a worktree, leaving the configured source checkout unchanged.

## Harness adjustment and rerun accounting

The first local-directory attempt ended at the harness's isolated-server startup probe timeout even though the server log showed application startup complete and no probe request. No executor task was claimed in that attempt. The harness probe was adjusted to wait up to 60 seconds, bypass inherited proxy settings, and report the last HTTP/error plus server-log path. Only the failed local-directory case was rerun; it passed as recorded above. The successful Git case was not rerun.

## Acceptance boundary

This is actual Codex execution through the isolated project-task/executor API harness, not a frontend browser interaction. It proves both resource kinds can be consumed and return a durable patch under the tested fixture. It does not prove a user can attach those resources in the current browser UI and launch that task end to end. It also does not prove credential rotation/revocation, a resource-specific post-binding revoke denial, or in-flight stop behavior. Existing CRUD, RBAC/redaction, persistence, event, queue/run-state, and transaction evidence remains reused from the [PRO-03 reconciliation](PRO-03-RESOURCE-LEAF-RECONCILIATION-2026-11-30.md); none was rerun here.

`PRO-03` remains partial evidence; no T09 leaf or distribution count changes. No broad suite, browser, deployment, or T19 gate ran.
