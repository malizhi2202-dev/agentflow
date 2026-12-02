# CHAT-RUNTIME-CORE-01 result (2026-11-29)

## Decision-model choice: accepted for this slice

The changed-code tests passed:

- Disposable MySQL API/worker tests: **6/6 passed**. They verify default-off behavior, explicit per-turn enable/disable, queue-time choice persistence, owner-private session preference, invalid input rejection, and no inference request when no model is bound.
- `_generate` fallback contract tests: **4/4 passed**. Hermes/DSh runtime errors and process-start errors try Codex; Codex unavailability is surfaced; cancellation does not start fallback.
- Current ChatWindow decision control: **1/1 passed** (22 other tests skipped by the name filter).

Commands:

```bash
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python scripts/run_backend_mysql_tests.py -m unittest \
  tests.test_api_integration.TestChatApiIntegration.test_send_message_passes_explicit_decision_model_choice \
  tests.test_api_integration.TestChatApiIntegration.test_send_message_rejects_non_boolean_decision_model_choice \
  tests.test_api_integration.TestChatApiIntegration.test_decision_model_session_preference_is_private_and_persisted \
  tests.test_chat_async_web.AsyncWebChatTests.test_decision_triage_is_not_called_by_default_and_choice_survives_queue \
  tests.test_chat_async_web.AsyncWebChatTests.test_explicit_turn_choice_is_frozen_in_run_and_session_false_can_override \
  tests.test_chat_async_web.AsyncWebChatTests.test_opted_in_but_unbound_decision_model_performs_no_inference_request

AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python scripts/run_backend_mysql_tests.py -m unittest \
  tests.test_chat_runtime.TestGenerate.test_hermes_and_dsh_runtime_errors_fall_back_to_codex \
  tests.test_chat_runtime.TestGenerate.test_hermes_and_dsh_process_start_errors_fall_back_to_codex \
  tests.test_chat_runtime.TestGenerate.test_runtime_error_keeps_original_failure_when_codex_is_unavailable \
  tests.test_chat_runtime.TestGenerate.test_runtime_cancellation_does_not_start_codex_fallback

npm test -- --run src/__tests__/ChatWindow.test.tsx -t 'supports a per-turn decision-model override and session default control'
```

The B1 migration suite and offline/online browser evidence are reused from [B1](B1-DECISION-OPT-IN-2026-11-27.md); the changed code did not alter those contracts. No broad backend/frontend suite or browser run was repeated.

## Real runtime → Codex queued path: not accepted

Each real canary used a disposable MySQL schema and the actual web route/worker path: authenticated message submission, a persisted queued run, `consume_one_queued_chat`, and the original assistant message/run read back after execution. Both Hermes and DSh attempts ended with the run marked `failed`; neither produced a persisted canary answer. The Hermes diagnostic observed provider selection `hermes` then `codex`, and the combined runtime error was classified as Codex fallback failure with an HTTP 402/quota indication. The DSh attempt also failed, but its failure was not separately classified. No raw provider output or credentials were retained.

Current acceptance consequence: the source-level fallback contract passes, but a real successful Codex takeover in the queued user path remains open until the local CLI/provider account can complete a Codex request. Do not rerun this canary unless CLI profile, account availability, or provider balance/configuration changes.

One observability limit was confirmed during source inspection: `_generate` returns `cli=codex` and `runtime_fallback_from=<runtime>` in its in-memory usage object, but the queued `ChatRun` continues to store the originally selected runtime and the fallback tags are not persisted to the message/run. Therefore this batch does **not** prove that the UI or later run history attributes the result to Codex. Keep runtime attribution persistence/UI visibility open for the A3/T19 acceptance boundary; do not claim the user can currently see it.

## Boundary

Decision-model opt-in is accepted for the exact API/worker/UI slice above. Runtime fallback is **partial**: deterministic contract tests pass, while real queued fallback, successful reply persistence, and durable actual-runtime attribution remain open. This does not close A3/A4, T09, or T19.
