# CHAT-RUNTIME-CORE-01 plan (2026-11-29)

## Bounded objective

Revalidate the current-code slice for explicit decision-model selection and Hermes/DSh failure to Codex fallback. This is one bounded primary-flow batch, not signoff for A–D, runtime parity, or the full delivery goal.

## Changed-code boundary

- `backend/services/chat_service.py::_generate` and `_fallback_to_codex`: runtime fallback and request-deadline propagation changed in the current tree.
- `backend/tests/test_chat_runtime.py`: fallback and cancellation regression coverage changed with the implementation.
- ChatRun/session choice fields and API path are present in the current tree; existing B1 evidence is reused for migration, browser, and unchanged UI contracts.

## Exact checks

1. Disposable MySQL/API and queued-worker choice persistence:
   - `tests.test_api_integration.TestChatApiIntegration.test_send_message_passes_explicit_decision_model_choice`
   - `tests.test_api_integration.TestChatApiIntegration.test_send_message_rejects_non_boolean_decision_model_choice`
   - `tests.test_api_integration.TestChatApiIntegration.test_decision_model_session_preference_is_private_and_persisted`
   - `tests.test_chat_async_web.AsyncWebChatTests.test_decision_triage_is_not_called_by_default_and_choice_survives_queue`
   - `tests.test_chat_async_web.AsyncWebChatTests.test_explicit_turn_choice_is_frozen_in_run_and_session_false_can_override`
   - `tests.test_chat_async_web.AsyncWebChatTests.test_opted_in_but_unbound_decision_model_performs_no_inference_request`
2. Current `_generate` fallback tests:
   - `test_hermes_and_dsh_runtime_errors_fall_back_to_codex`
   - `test_hermes_and_dsh_process_start_errors_fall_back_to_codex`
   - `test_runtime_error_keeps_original_failure_when_codex_is_unavailable`
   - `test_runtime_cancellation_does_not_start_codex_fallback`
3. Current UI choice interaction: `ChatWindow.test.tsx` test `supports a per-turn decision-model override and session default control`.
4. One real queued web-chat canary each for Hermes and DSh: authenticated HTTP send, durable MySQL `ChatRun`, actual queue worker, then verify the result was persisted on the original message. Instrument `_generate` in-process to observe only returned `cli` and `runtime_fallback_from`; do not print prompt, response, credentials, or raw provider diagnostics. This was strengthened from a direct `_generate` call after clarifying that “main path” means the user's queued conversation path.

## Reused evidence

- B1 migration, full ChatWindow, and offline/online browser checks from `B1-DECISION-OPT-IN-2026-11-27.md`, because those changed contracts are outside the current fallback code hunk.
- 2026-11-27 CLI adapter diagnosis/version evidence as historical context only; the current-code canaries below provide the fresh path evidence.

## Out of scope

Healthy Hermes/DSh model success, Claude Code handoff, context fidelity across runtimes, swarm, real chat-triage inference/quality, B2/B3, broad browser flows, full backend/frontend suites, T09, and T19. These remain open in the unified goal.

## Freeze/reopen rule

Freeze this exact slice only if selected tests and both canaries pass. Reopen only on a relevant implementation/contract change, a reproduced failure, or a T19 finding. Do not rerun B1 migration/browser suites to refresh counts.
