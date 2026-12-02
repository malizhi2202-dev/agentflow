# Project description changes during an active task run (2026-11-30)

## Scope

Determine what happens when an owner changes project description after an execution has started. This covers the local Provider task path and remote executor task path. It does not cover project deletion, access revocation, or generic concurrent edits.

## Fixed-source comparison

- Baseline Mutica source: `757732a205239357e8893ffbf20b8cb465bc1a83`.
- Mutica `server/internal/handler/project.go::UpdateProject` persists the new description and publishes `project:updated`. It does not invalidate a task/run or cancel its active executor. The description is read into `claimProjectContext` when the daemon claims the task and rendered into that task's brief. Source review found no project-update listener that revokes an already claimed run; Mutica Go tests were not run.
- AgentFlow puts the project context into the local task prompt and remote claim prompt with a source fingerprint. Local ChatRun publication calls `assert_execution_memory_current`; remote heartbeat/complete calls `_remote_prompt_sources_current`, which rebuilds the prompt from a fresh DB session and compares the saved fingerprint.

## Verification

- Remote executor: `ExecutorClaimTests.test_remote_result_is_discarded_when_project_description_changes_in_flight` passed **1/1** against disposable MySQL in **15.018 s**. It claims a task with `ORIGINAL_BRIEF`, updates the description, observes `cancel_requested` on heartbeat, and verifies a late completion is cancelled and its stale summary is not stored.
- Local Provider: added `TestAgentExecutionContext.test_changed_project_description_discards_an_inflight_provider_reply`; it passed **1/1** against disposable MySQL in **14.533 s**. During a blocked provider call, the owner changes only the description while project access remains; after the provider returns, the message is `stopped`, the late reply is absent, and the task run records `cancel_reason=context_revoked`.
- Both tests use a fake provider or remote completion response; no live model/runtime was invoked.

## Disposition

This is an intentional AgentFlow difference. A project description is part of the exact prompt context. If the owner edits it while a task is running, AgentFlow refuses to publish the answer produced from the stale instructions; the task must be explicitly retried to use the new description. Mutica keeps the already-claimed run active. This gives owners immediate effect for corrected project instructions, with the cost that even a harmless description edit can stop in-flight work.

The tests cover the local and remote project-task paths for this tuple. This does not sign off the `project update` action or promote a T09 leaf; authorization/name lookup and concurrent-update tuples remain separate gates. Reuse this evidence and do not rerun either case absent a relevant code or contract change.
