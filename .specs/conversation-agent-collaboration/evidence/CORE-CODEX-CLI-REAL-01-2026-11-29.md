# CORE-CODEX-CLI-REAL-01 result (2026-11-29)

## Decision

The local Codex CLI is a valid substitute for the blocked provider canary for the bounded primary chat/fallback path. This is **not** evidence that a live Hermes or DSh process itself failed and then recovered; the initiating Hermes error below was injected so only the Codex fallback transport was real.

## Environment

- Codex CLI: `codex-cli 0.171.0-alpha.13.2`.
- `codex login status`: `Logged in using ChatGPT` (no credential material was read or recorded).
- Backend: authenticated `TestClient` and actual `consume_one_queued_chat` worker, with a disposable MySQL database created/dropped by `scripts/run_backend_mysql_tests.py` from `mysql+pymysql://root@127.0.0.1:3307/mysql`.
- Codex call used the CLI's local default model, `--sandbox read-only`, ephemeral session, and temporary working directory. Only the status/marker result was retained; no raw model output or credentials were recorded.

## Codex→Codex queued chat

Command shape:

```bash
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' \
  python3 scripts/run_backend_mysql_tests.py -c '<inline Python acceptance harness>'
```

The inline harness instantiated `AsyncWebChatTests` against the wrapper's disposable database, changed its Agent to `runtime=codex`, `model_provider=cli`, left `model_name` empty, submitted an authenticated async Web chat asking for `CODEX_LOCAL_ACCEPTANCE_OK`, consumed one queued run, then read the original `ChatRun` and assistant `Message` back. It asserted the queue was consumed, run/message were `done`, the marker was present, and no `WorkItem` was created.

Result: **passed** — HTTP 200; execution mode `provider`; worker consumed the run; run/message `done`; marker present; zero WorkItems.

## Hermes failure→real local Codex fallback

The original 402 evidence came from the Hermes canary's fallback attempt; it was not a DSh 402. The DSh canary failed without a recorded status classification. Source inspection found that `_fallback_to_codex` passed the literal model name `codex`, which the CLI encodes as `--model codex`; the successful Codex→Codex canary left the model empty and used the installed CLI's default.

TDD evidence:

1. Added `TestGenerate.test_codex_fallback_uses_local_cli_default_model`.
2. RED: the test failed as expected because the fallback passed `model_name='codex'` instead of `''`.
3. GREEN: the fallback now passes an empty model name, preserving the configured local Codex CLI default. The focused Hermes/DSh fallback contract, cancellation, unavailable-Codex and new default-model tests passed **5/5**:

```bash
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' \
  python3 scripts/run_backend_mysql_tests.py -m unittest \
  tests.test_chat_runtime.TestGenerate.test_hermes_and_dsh_runtime_errors_fall_back_to_codex \
  tests.test_chat_runtime.TestGenerate.test_hermes_and_dsh_process_start_errors_fall_back_to_codex \
  tests.test_chat_runtime.TestGenerate.test_runtime_error_keeps_original_failure_when_codex_is_unavailable \
  tests.test_chat_runtime.TestGenerate.test_runtime_cancellation_does_not_start_codex_fallback \
  tests.test_chat_runtime.TestGenerate.test_codex_fallback_uses_local_cli_default_model -v
```

Then one real queued fallback acceptance used the same wrapper/inline-harness shape. The harness submitted an async Web chat pinned to `runtime_exec` for Hermes, injected one deterministic `RuntimeExecError` in `runtime_exec.execute`, and allowed `_fallback_to_codex` to invoke the actual local Codex CLI. It wrapped `_generate` only to capture its returned in-memory usage metadata. Assertions required one injected initial runtime call, one consumed queue item, persisted run/message `done`, marker present, in-memory `cli=codex` and `runtime_fallback_from=hermes`, and zero WorkItems.

Result: **passed** — HTTP 200; `execution_mode=runtime_exec`; one Hermes error; worker consumed the run; run/message `done`; marker present; `fallback_cli=codex`; `fallback_from=hermes`; zero WorkItems.

## Files changed and remaining boundary

- `backend/services/chat_service.py`: stop forcing the synthetic model name `codex` during fallback; allow the local Codex CLI default model.
- `backend/tests/test_chat_runtime.py`: pin that fallback contract.
- The earlier live Hermes/DSh first-stage provider canaries were not repeated. This evidence proves the real local Codex fallback and queued persistence after a deterministic Hermes execution failure, but not live Hermes/DSh process invocation, DSh-specific real fallback, durable runtime attribution in history/UI, or T19 deployment gates. The old 402 diagnostic had no raw provider detail retained, so the forced model is a confirmed code discrepancy and plausible cause, not proven as the sole historical 402 cause.
