# CHAT-SUGGEST-01 Persistence Implementation Plan

> **For agentic workers:** Execute inline, task by task. Each implementation step begins with a failing focused test.

**Goal:** Persist refreshed follow-up suggestions on their assistant message so the current session history restores them after reload.

**Architecture:** Store the sanitized suggestion array in a nullable JSON field on `messages`, matching Mutica's message-scoped `quick_actions` shape. Update the existing refresh route only after its fresh owner/workspace/Agent/latest-turn checks; reuse `Message.to_dict()` and the existing history route for readback. The UI derives persisted pills from the latest message and keeps only transient generation/error state locally.

**Tech Stack:** FastAPI, SQLAlchemy/MySQL, numbered `backend/migrations.py`, React/TypeScript, Vitest, existing MySQL and Chromium acceptance runners.

**Spec:** [CHAT-SUGGEST-01 source reconciliation](CHAT-SUGGEST-01-SOURCE-RECONCILIATION-2026-11-30.md), candidate contract in `../CANDIDATE-LEAVES.md`.

## Global constraints

- Preserve owner/workspace and Agent invoke checks, latest completed assistant-turn checks, and the post-generation fresh-session revalidation.
- Do not create a user `Message` or `ChatRun` for a suggestion refresh.
- Keep provider errors and stale/revoked requests from overwriting stored suggestions.
- Reuse existing MySQL/API and offline/online browser evidence; rerun only focused changed behavior.
- T19 whole-delivery checks remain separate.

## Review focus

- A newer turn arrives during generation: do not persist the result onto a stale assistant turn.
- Agent access is revoked during generation: do not return or persist suggestions.
- Provider generation fails: preserve the prior persisted suggestions.
- A second regeneration succeeds: replace the prior array rather than append duplicates.
- Reload and another user's request: restore only the correct owner's message-bound suggestions.

## Approaches

1. **Add a JSON field to `messages` (selected).** It mirrors Mutica's message-level association, automatically inherits message owner/session scoping, and uses the existing history API. It stores the current array per assistant turn without a new join or lifecycle table.
2. **Create a `chat_message_suggestions` table.** This supports explicit version history but adds a new entity, migration, read join, and cleanup behavior that Mutica does not require.
3. **Use browser storage.** Rejected because another browser/device cannot restore the suggestions and server history does not carry them.

The user requested Mutica alignment. The message JSON field is the closest match with the smallest change surface; regenerating replaces the array, as in Mutica.

## Files and responsibilities

- `backend/models/message.py`: define and serialize the message-scoped JSON array.
- `backend/migrations.py`: add reversible migration 194 for `messages.quick_actions_json`.
- `backend/routes/chat_api.py`: persist validated suggestions after existing fresh-session checks.
- `backend/tests/test_chat_suggestions.py`: prove successful persistence/readback, replacement, and failure/no-write behavior.
- `frontend/src/components/chat/types.ts`: type persisted quick actions on a message.
- `frontend/src/components/ChatWindow.tsx`: render latest message's persisted suggestions after load; keep request pending/error state transient.
- `frontend/src/__tests__/ChatWindow.test.tsx` and/or the existing ConversationCenter tests: prove persisted suggestion rendering and click-to-send.
- Existing browser acceptance flow/evidence: verify regenerate → reload → suggestions remain → click sends in same conversation.

## Tasks

### Task 1: Persist and return suggestions on the assistant message

- [x] Add failing MySQL API assertions that successful refresh stores an array on the target assistant message and that `GET /api/chat/{id}/messages` returns it.
- [x] Add failing replacement and provider-failure assertions: regeneration replaces, while provider/revocation/stale failures do not overwrite existing data.
- [x] Run only `tests.test_chat_suggestions` with the disposable MySQL runner and confirm the new persistence assertions fail for the missing field/write.
- [x] Add migration 194, `Message.quick_actions_json`, and serialization as `quick_actions` (empty array when absent); persist the sanitized result only after fresh-session revalidation.
- [x] Rerun `tests.test_chat_suggestions` and migration discipline; confirm existing no-new-Message/no-new-ChatRun checks still pass.

### Task 2: Restore and use persisted suggestions in ChatWindow

- [x] Add a failing ChatWindow regression for rendering suggestions carried by the latest loaded assistant message and clicking one through the existing `onSend` path.
- [x] Extend the shared `Message` type and render message-bound suggestions; retain only transient request state locally.
- [x] Run the focused ChatWindow test file and frontend typecheck.

### Task 3: Verify one reload flow

- [x] Run one focused offline browser flow that refreshes suggestions, reloads history, confirms the pills remain, then clicks a pill and confirms the next user message is in the same conversation.
- [x] If the same flow can run against the online local fixture without broad setup, run it once online; do not rerun unrelated browser suites.
- [x] Record commands, output, and any limitation in a leaf evidence file; rerun the ledger checker and `git diff --check`.
