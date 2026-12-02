# PRO-03 browser project resource attach-and-run — 2026-11-30

## Scope and environment

Current delivery browser flow on Vite `5173` → backend `8000`, workspace `测试工作区`, disposable project and data created under test account `admin`. Browser plugin was unavailable; Chromium + Playwright installed only under `/tmp` were used. All task execution used the real local DSh CLI (`0.1.3-alpha.2`) through a temporary AgentFlow executor. No Codex runtime was used in this batch.

The browser associated a Git repository, created a project task, assigned the DSh Agent and observed the task run and saved patch. It then removed that Git resource, associated an executor-bound local directory in `worktree` mode, created and assigned a second project task, and observed the run and patch. Test objects: Project **#8**, Git resource **#3**, local-directory resource **#4**, DSh Agent **#48**, Git task **#38**, local task **#39**. The temporary executor was `75c2b428-291a-4e45-8985-e372d653643b` and has been revoked.

## Results

- **Git resource:** browser API returned `201` for `https://github.com/octocat/Hello-World.git`. The first dispatched run failed before editing because AgentFlow passed unsupported DSh option `--json`. The run timeline showed an empty change set and the exact CLI error. After the minimal argv fix, the same task was retried through the browser and completed successfully. Run ID `retry-cc27d543c8444cf9a39af44f9b47a1de`; branch `agentflow/task-38-task-38-20261130070921659019`; `README` only; returned patch **147 bytes**; marker `AGENTFLOW_PRO03_DSH_GIT_20261130` present; no `git push` or remote mutation.
- **Local-directory resource:** browser API returned `201` for an executor-bound path, with `execution_mode=worktree`. The project resource card showed the selected executor and isolated worktree mode. Task **39** completed as run `task-39-20261130071419311663`; the returned patch was **202 bytes** and contained `AGENTFLOW_PRO03_DSH_LOCAL_20261130`. Source checkout remained on branch `main`, with its README and pre-existing dirty Git status unchanged.
- The exact failing regression test was observed RED before the code change and GREEN afterward:

  ```sh
  PYTHONPATH=backend:scripts python -m unittest tests.test_runtime_executor_client.RuntimeExecutorClientTests.test_builds_allowlisted_cli_argv_without_shell_interpolation
  ```

  RED: expected DSh argv without `--json`, actual argv still contained `--json`. GREEN: **1/1 passed**. The real browser rerun confirms DSh headless accepted the positional task and returned the patch.

Screenshots: [Git task execution log](artifacts/PRO-03-dsh-git-task.png), [local worktree task execution log](artifacts/PRO-03-dsh-local-task.png).

## Fix

The installed DSh headless CLI documents the task as positional text and accepts `--profile` plus `-h`; it rejects `--json`. `scripts/runtime_executor.py::build_cli_argv` now passes the task positionally for both PATH-discovered and configured DSh binaries. The focused regression test asserts this invocation contract. No `--patch` compatibility behavior was changed.

## Cleanup and remaining boundary

The test tasks, Agent, Project, and temporary executor were deleted/revoked after collecting evidence; the DSh daemon was stopped. The disposable local checkout and Playwright/browser artifacts remain under `/tmp` for this active bounded batch and contain no credentials. Temporary executor token was not written to the repository or evidence.

This closes the current-delivery browser attach-and-run acceptance for both resource types. It does not prove credential rotation/revocation or the resource-specific post-binding revocation → next-run denial / in-flight stop pair. `PRO-03` remains partial evidence; no T09 leaf/count promotion, broad suite, deployment, or T19 gate ran.
