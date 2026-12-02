# A2 concurrent first-message title acceptance — 2026-11-30

## Contract

Two concurrent first sends into the same empty Web conversation must both be durably accepted. The initial title must match the first user message committed to that conversation, with no message or run dropped and no task side effect.

## Verification

- Environment: `scripts/run_backend_mysql_tests.py` with a disposable MySQL database; no model runtime was called.
- Exact test: `tests.test_chat_titles.ChatTitleTests.test_concurrent_first_messages_keep_title_from_first_committed_turn`.
- Result: **1/1 passed** (14.394 seconds). Both authenticated requests returned 200; both user/assistant pairs persisted; both assistant placeholders and ChatRuns remained queued; the conversation title matched the earliest persisted user message; WorkItems remained zero.
- `python3 -m py_compile backend/tests/test_chat_titles.py`: passed.
- Scoped whitespace scan over the test and changed evidence/status files: passed.

## Boundary

This closes only the concurrent first-message title race. Attachment-only chat input/title remains unsupported by the chat API, so A2 is still partial. No broad title, backend, browser, or build suite was rerun.
