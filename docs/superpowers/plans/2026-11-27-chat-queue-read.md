# Chat Queue Read Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add owner-private session queue snapshots and workspace pending-run summaries without exposing queued message bodies outside their owning session.

**Architecture:** Add authenticated read-only chat APIs over persistent `ChatRun` rows. Session snapshots return the oldest active run as head plus FIFO queued follow-ups with their original user-message bodies; workspace summaries and has-any return only run/status/conversation identifiers and apply the same owner/workspace/current-Agent visibility predicates. The Conversation Center displays the selected session queue state and a paginated pending summary using these APIs.

**Tech Stack:** FastAPI, SQLAlchemy, MySQL disposable test harness, React, TypeScript, Vitest.

**Spec:** `.specs/mutica-functional-parity/CROSSWALK.md` → `CHAT-QUEUE-READ-01`.

## Global Constraints

- Keep sessions private to their owner and selected workspace; admin role does not widen private conversation visibility.
- Session queue content is readable only by that conversation's owner.
- Cross-session pending summaries and has-any responses must not contain message content or attachment data.
- Read paths must not mutate `ChatRun`, `Message`, or conversation state.
- Include only runs in `queued` or `running`; preserve FIFO ordering by persistent run ID.

## Review Focus

- Another owner/workspace or currently invisible Agent cannot affect list contents or has-any.
- Archived sessions remain readable as history but queue state must reflect only actually active runs.
- A `running` head must not cause later queued input to be reported as the head.
- Summary pagination totals are computed after ACL filtering and never serialize message bodies.
- Empty queue, stale terminal runs, and deleted Agent references return stable empty/minimal results.

---

### Task 1: Owner-private queue read APIs

**Files:**
- Modify: `backend/routes/chat_api.py`
- Test: `backend/tests/test_chat_queue.py`
- Modify: `.specs/mutica-functional-parity/ENTRYPOINTS.md`
- Modify: `.specs/mutica-functional-parity/CROSSWALK.md`
- Modify: `.specs/mutica-functional-parity/TASK.md`

**Interfaces:**
- Produce `GET /api/chat/conversations/{conversation_id}/pending-runs` with `head`, FIFO `queued`, and `total` fields.
- Produce `GET /api/chat/pending-runs?offset=&limit=` with privacy-minimized rows and ACL-filtered `total`.
- Produce `GET /api/chat/pending-runs/has-any` returning `{has_any: boolean}` over the same scope.

- [x] Write MySQL integration tests for owner snapshot/head/FIFO contents, other-owner/workspace denial, summary no-body projection, Agent visibility, has-any, and terminal-run exclusion.
- [x] Run those tests and confirm the new API cases fail because routes are absent.
- [x] Implement stable queue query/projection helpers and the three read-only routes.
- [x] Re-run the new API tests and existing chat queue/lifecycle tests.
- [x] Update entrypoint/crosswalk evidence and record the actual test output.

### Task 2: Conversation Center queue visibility

**Files:**
- Modify: `frontend/src/pages/ConversationCenter.tsx`
- Create: `frontend/src/components/chat/ChatPendingRuns.tsx`
- Test: `frontend/src/__tests__/ConversationCenter.test.tsx`
- Test: `frontend/src/__tests__/ChatPendingRuns.test.tsx`

**Interfaces:**
- The current session reads its queue snapshot and labels head/follow-ups without duplicating message text already shown in the transcript.
- A compact “待处理” panel reads the summary endpoint, uses 20-row pagination, and never renders another session's message body.
- Refresh after chat events and workspace/user changes; ignore stale responses.

- [x] Add component tests for redacted summaries, pagination, empty state, and stale-response protection.
- [x] Run the tests to confirm the queue panel behavior is absent.
- [x] Implement the compact panel and current-session summary using the APIs from Task 1.
- [x] Run targeted Vitest, typecheck, ESLint, and production build.
- [x] Exercise the queue UI in offline and online Chromium with the disposable MySQL stack and record the result.

### Final review

- Self-review (no subagent reviewer per current collaboration instructions): checked owner/workspace and Agent ACLs, summary body redaction, FIFO IDs, stale-scope responses, and head wait-reason wording. One user-facing wording issue was fixed with a RED→GREEN component regression. No outstanding Critical/Important findings remain for this slice.
