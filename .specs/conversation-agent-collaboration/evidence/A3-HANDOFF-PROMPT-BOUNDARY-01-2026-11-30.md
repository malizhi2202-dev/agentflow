# A3 handoff prompt-boundary diagnostic — 2026-11-30

## Scope

Trace one two-Agent Web conversation through the authenticated API, durable MySQL queue worker, chat history assembly and Codex CLI prompt serialization. Replace only the OS subprocess boundary with a fake runner; make no real model call.

## Verification

- Exact test: `tests.test_chat_queue.ChatQueueTests.test_handoff_reply_reaches_serialized_codex_prompt`.
- Environment: disposable MySQL via `scripts/run_backend_mysql_tests.py`.
- Result: **1/1 passed** (12.260 seconds). The real API/worker path completed both queued `ChatRun`s. At the second Codex argv boundary, the fake runner observed both the unique first-turn marker and `[此前由 CLI Agent A 回复]`. No WorkItem was created.
- The test retained only two booleans for the second prompt; it did not print or persist prompt text or fixture replies.
- `python3 -m py_compile backend/tests/test_chat_queue.py`: passed. Scoped whitespace scan: passed.

## Interpretation and limits

This proves the current code path serializes the completed previous Agent reply into the Codex prompt argument. It does not prove model compliance or reproduce the exact earlier live prompt. The earlier local Codex run still failed its real fact-recall assertion; its raw reply was not retained, and that live acceptance was not repeated. A3 remains partial. No production code change was justified by this diagnostic.
