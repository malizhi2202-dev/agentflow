# CORE-RUNTIME-TRACE-01 — durable chat runtime attribution

Date: 2026-11-29, Asia/Shanghai 23:23–23:42  
Batch plan: [durable chat runtime attribution](../../../docs/superpowers/plans/2026-11-29-durable-chat-runtime-attribution.md)

## Scope

Persist the requested runtime (existing `ChatRun.runtime_name`), actual runtime, fallback source, and a stable safe fallback reason. Return the trace with assistant messages from owner-scoped history. Reuse the approved local Codex→Codex quota substitute and the already accepted real local Codex fallback evidence; no upstream Hermes/DSh canaries were repeated.

## RED

Added `test_runtime_fallback_trace_is_persisted_and_returned_in_history` first. On a disposable MySQL schema it failed at the intended assertion because `ChatRun.actual_runtime_name` did not exist yet. The first bare test command had no `DATABASE_URL` and stopped before tests; reran with the repository disposable-MySQL wrapper using the local backend process's configured URL. The wrapper created and dropped a random `af_test_*` schema; no production tables were changed.

## Implementation

- Migration `192_chat_run_runtime_attribution` adds nullable `actual_runtime_name`, `runtime_fallback_from`, and `runtime_fallback_reason` columns, with an idempotent down migration.
- Successful Hermes/DSh fallback records the actual Codex runtime and a stable code (`runtime_execution_error`, `runtime_unavailable`, `runtime_timeout`, or `runtime_error`). Raw exceptions, provider responses, stderr, and quota details are not stored in these fields.
- Successful non-fallback model calls record requested runtime as actual runtime.
- Owner-scoped conversation history returns `runtime_trace: {requested, actual, fallback_from, fallback_reason}` for assistant messages linked to a ChatRun. Legacy and queued rows remain readable with null actual/fallback fields.

## Verification

Disposable MySQL named tests passed:

- `tests.test_agent_channel_supplement.TestChatServiceIntegration.test_runtime_fallback_trace_is_persisted_and_returned_in_history`
- `tests.test_agent_channel_supplement.TestChatServiceIntegration.test_successful_runtime_trace_uses_requested_runtime`
- `tests.test_chat_queue.ChatQueueTests.test_message_history_api_returns_persisted_runtime_trace_owner_only`
- `tests.test_chat_queue.ChatQueueMigrationTests.test_migration_adds_chat_runtime_attribution_once`

The fallback integration test was rerun after adding the raw-error and cross-owner assertions and passed. The API test verified Alice receives the Hermes→Codex trace and Bob receives 404 for Alice's conversation.

The migration version-order check initially named the wrong unittest class, so no test ran in that invocation. The corrected command `tests.test_migrations_discipline.TestMigrationDiscipline.test_migration_versions_are_unique_and_ordered` passed (**1/1**). `py_compile` for the five changed Python files and `git diff --check` passed.

## Residuals

This closes durable API/MySQL attribution for the deterministic Hermes-error→real local Codex fallback slice. It does not prove live Hermes/DSh startup, DSh-specific real fallback, Codex→Claude Code→DSh→Codex handoff, a frontend runtime badge, full T09 parity, or T19 deployment gates. The 402 remains attributed to Hermes canary's Codex upstream fallback; it was not a classified DSh 402. The user's approved Codex→Codex substitute remains the accepted quota-blocked checkpoint boundary.
