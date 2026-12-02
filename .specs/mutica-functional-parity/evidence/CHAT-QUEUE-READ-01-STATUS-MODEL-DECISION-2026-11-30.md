# CHAT-QUEUE-READ-01 Status Model Decision (2026-11-30)

## Decision

`CHAT-QUEUE-READ-01` is **verified intentional difference** for the frozen AgentFlow self-host Web queue contract. AgentFlow intentionally exposes the user-visible pending lifecycle (`queued` and `running`) instead of persisting every Mutica worker/dispatcher status as a separate `ChatRun` state. This is a deliberate abstraction boundary, not a claim that the two internal state machines are identical.

## Fixed Mutica contract

At SHA `757732a205239357e8893ffbf20b8cb465bc1a83`, the session/global pending queries include `queued`, `dispatched`, `running`, `waiting_local_directory`, and `deferred`. The session head sorts claimed work ahead of deferred and queued work. Source locations and query details are recorded in [the source reconciliation](CHAT-QUEUE-READ-01-SOURCE-RECONCILIATION-2026-11-30.md).

## AgentFlow contract and intentional mapping

| Mutica read state | AgentFlow user-visible behavior | Decision |
|---|---|---|
| `queued` | Durable `ChatRun.status=queued`; offline/disabled runtime is reported as a wait reason. The worker does not claim it while the configured runtime is unavailable. | Same user-visible queued/wait behavior, required by the product's “runtime offline → queued, retain input, do not fail” rule. |
| `dispatched` | Claim is an atomic transition from `queued` to `running`; there is no persisted intermediate `dispatched` state. | Intentional internal-state collapse. |
| `running` | Durable `ChatRun.status=running`, exposed as the current session head. | Same user-visible active state. |
| `waiting_local_directory` | No distinct ChatRun state is exposed by the Web queue API. Local-directory browsing/binding remains a separate, still-partial `DIR-01` capability. | Intentional queue-surface boundary; this decision does not sign off `DIR-01` or claim local-directory wait parity. |
| `deferred` | There is no separate deferred ChatRun state. Work known not to have started remains `queued` when a runtime is offline. | Intentional read-model difference. Deferred retry/recovery behavior belongs to its own worker and run lifecycle contract; this queue-read decision does not claim that lifecycle is equivalent. |

The session endpoint returns the running head followed by priority/FIFO queued inputs. The workspace list is paginated, workspace/creator/current-Agent scoped, and omits message bodies; `has-any` uses the same active set. These are the user-visible queue-read behaviors this leaf covers. This decision signs the read projection only; it does not sign off deferred retry/recovery semantics or local-directory execution.

## Reused evidence (not rerun)

- [CHAT-QUEUE-READ implementation and verification](CHAT-QUEUE-READ-2026-11-27.md): disposable MySQL 31/31, ChatPendingRuns/ConversationCenter 16/16, offline and online Chromium queue flows `passed=true`, `errors=[]`; covers owner/privacy, FIFO/priority, redacted paging, current Agent ACL, has-any, offline wait reason, and reload.
- Current source: `backend/routes/chat_api.py` queries only `queued/running`; `backend/services/chat_queue.py` atomically claims queued work by moving it to running; `backend/models/chat_run.py` has no other persisted nonterminal state.
- The user-facing offline queue wording is centralized in `frontend/src/components/chat/chatSemantics.ts`; result-unknown no-auto-replay policy is recorded in `../DEV.md` under ISS-08 and runtime recovery.

No product code changed in this decision batch and no tests were rerun. Existing evidence is reused for the exact current contract it covers. The full assembled-delivery gate remains T19.

## Reopen conditions

Reopen this decision if AgentFlow adds a chat path that waits on local-directory readiness, adds a persisted deferred retry state, or changes queued/offline admission semantics. Verify that new behavior with a focused MySQL/API/UI slice before changing this leaf status. `DIR-01` remains independently partial.
