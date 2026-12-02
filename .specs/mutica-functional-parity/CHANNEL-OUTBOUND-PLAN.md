# Persistent channel reply delivery Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Persist and deliver external-channel Agent replies after the linked ChatRun completes, without duplicate sends after an ambiguous provider outcome.

**Architecture:** Add a MySQL `ChannelOutboundDelivery` ledger keyed uniquely by callback receipt and ChatRun. Create it atomically at callback admission with encrypted destination and route fingerprint, activate it atomically with terminal ChatRun state, and use a shared fenced claim path for inline delivery and the recovery worker.

**Tech Stack:** FastAPI, SQLAlchemy ORM, MySQL migrations, existing channel adapters, `unittest` disposable-MySQL harness.

**Spec:** `.specs/mutica-functional-parity/CHANNEL-OUTBOUND-DESIGN.md`

## Global Constraints

- MySQL only; all tests use a disposable random `af_test_*` schema.
- Never store external channel credentials or response body copies in the delivery ledger.
- External target is encrypted at rest.
- Never automatically resend an expired or ambiguous provider send.
- Recheck conversation, channel configuration, and run state immediately before external send.
- Do not restart or overwrite the running deployment service.

## Review Focus

- Duplicate callback or parallel inline/worker claims: unique receipt/run links and atomic pending-to-sending CAS allow at most one send.
- Process death between claim and provider call, or provider response and DB commit: expired sending becomes unknown and is not replayed.
- Offline queued run: terminalization creates pending delivery so the recovery worker eventually sends without rerunning the Agent.
- Archived conversation or changed/disabled channel route: cancel before sending and discard decrypted target.
- Secret handling: target ciphertext only in delivery row; credentials are loaded from the current config only after matching the stored route fingerprint.

---

### Task 1: Delivery ledger and atomic admission

**Files:**
- Create: `backend/models/channel_outbound_delivery.py`
- Modify: `backend/models/__init__.py`
- Modify: `backend/migrations.py`
- Modify: `backend/services/chat_service.py`
- Modify: `backend/routes/channel_api.py`
- Test: `backend/tests/test_channel_outbound_delivery.py`
- Test: `backend/tests/test_migrations.py`

**Interfaces:**
- `ChannelOutboundDelivery` stores `chat_run_id`, `receipt_id`, `channel_config_id`, `conversation_id`, `agent_message_id`, `channel_type`, encrypted destination, route fingerprint, status, claim token/lease, attempt count, provider message ID, error code, and timestamps.
- `ChatService.admit_channel_callback(..., channel_type, target_conversation_id)` creates one `waiting_for_run` delivery in the same DB transaction as messages, ChatRun, and admitted receipt.
- `channel_route_fingerprint(config) -> str` hashes channel type, webhook UUID, encrypted credential blob, enabled, and active status without storing the credential.

- [x] Write migration/model and test that fresh/upgrade schemas have a unique delivery per run and receipt, status index, encrypted target field, and required foreign keys.
- [x] Verify the migration test fails before adding migration `119_channel_outbound_deliveries`.
- [x] Add callback admission tests that assert the delivery is created atomically with the receipt/ChatRun and target is not stored in plaintext.
- [x] Update callback admission to pass the provider conversation ID and create the waiting ledger row.
- [x] Run migration and callback admission MySQL tests.

### Task 2: Activate delivery with every terminal ChatRun path

**Files:**
- Create: `backend/services/channel_outbound_delivery.py`
- Modify: `backend/services/chat_queue.py`
- Test: `backend/tests/test_channel_outbound_delivery.py`
- Test: `backend/tests/test_channel_binding_permissions.py`

**Interfaces:**
- `activate_channel_delivery(db, run, answer, terminal_status) -> ChannelOutboundDelivery | None` moves `waiting_for_run` to `pending` for `done`/`failed` with a persisted answer; it marks cancellation/archival non-sendable.
- `reconcile_expired_channel_delivery_claims(db, now=None) -> int` marks expired `sending` rows `unknown`, never `pending`.

- [x] Add tests proving done and failed ChatRuns activate once; cancelled runs and archived conversations cancel; repeat terminalization is idempotent.
- [x] Add tests for inline completion and the queued ChatRun worker completion path.
- [x] Call activation inside the same terminal-state transaction in `finish_online_chat_run` and `consume_one_queued_chat`, including the external callback fail-closed path.
- [x] Run chat queue, archive, and channel permission MySQL suites.

### Task 3: Shared fenced delivery and recovery worker

**Files:**
- Modify: `backend/services/channel_outbound_delivery.py`
- Modify: `backend/main.py`
- Modify: `backend/routes/channel_api.py`
- Test: `backend/tests/test_channel_outbound_delivery.py`

**Interfaces:**
- `claim_channel_delivery(db, delivery_id, owner_token, now=None) -> bool` atomically claims only `pending` rows.
- `deliver_channel_outbound(delivery_id, session_factory=None) -> dict` returns `{status, channel_message_id}` for `sent`, `pending`, `sending`, `unknown`, `failed`, or `cancelled`.
- `deliver_one_pending_channel_message(session_factory=None) -> bool` claims and sends one pending ledger row.
- `channel_outbound_dispatch_loop()` polls at bounded concurrency alongside existing persistent dispatch loops.

- [x] Add a local HTTP stub adapter test that proves successful send persists its provider message ID exactly once.
- [x] Add a parallel worker/inline claim test proving only one adapter call occurs.
- [x] Add crash-boundary tests for expired sending -> unknown, no resend; provider timeout -> unknown, no resend; route archive/config drift -> cancelled without send.
- [x] Implement the shared claim and send path; load/decrypt credentials only after revalidating route and conversation.
- [x] Start and stop the bounded delivery loop in application lifespan; route newly completed inline callbacks through the same delivery function for a fast response.
- [x] Run the new MySQL tests and migration rollback check.

### Task 4: Callback responses and parity regression

**Files:**
- Modify: `backend/routes/channel_api.py`
- Test: `backend/tests/test_channel_binding_permissions.py`
- Test: `backend/tests/test_channel_archive.py`
- Modify: `.specs/mutica-functional-parity/TASK.md`
- Modify: `.specs/mutica-functional-parity/DEV.md`

- [x] Test duplicate callback responses expose delivery status and never reexecute Agent or send twice.
- [x] Test queued external callback returns 202, then a terminal ChatRun is delivered by the worker without a second Agent run.
- [x] Replace direct provider-send handling with ledger status mapping; preserve provider response message ID when delivery is known.
- [x] Run the complete channel callback/delivery, queue, archive, receipt, and migration MySQL suites.
- [x] Run `py_compile` and scoped `git diff --check`; record exact checks and any residual limits. Do not close T18 until actual local provider-stub flow and real runtime matrix are both reviewed.
