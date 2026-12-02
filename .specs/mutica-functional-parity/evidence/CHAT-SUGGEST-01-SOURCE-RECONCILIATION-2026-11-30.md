> Status update (2026-11-30): this source-gap finding was true before the persistence batch and is superseded by [CHAT-SUGGEST-01 persistence acceptance](CHAT-SUGGEST-01-PERSISTENCE-2026-11-30.md), which signs the leaf `verified aligned`. Keep this file as historical contract-reconciliation evidence.

# CHAT-SUGGEST-01 Source Reconciliation (2026-11-30)

## Scope

Bounded source/evidence audit only. No product code changed and no previously passing tests or browser flows were rerun. Mutica source was inspected at fixed SHA `757732a205239357e8893ffbf20b8cb465bc1a83`.

## Frozen Mutica behavior

- `server/cmd/server/router.go:2349` registers the owner-gated refresh route. `server/internal/handler/chat.go:1093-1169` validates the current user, workspace session, Web channel, active session, callable Agent, and requested latest assistant-message ID. Stale/no-turn/busy requests are rejected; accepted refresh starts suggestion generation without creating another Agent task.
- `server/internal/service/chat_quick_actions.go:230-285` writes generated actions onto the existing assistant message via `SetChatMessageQuickActionsByTask`, then publishes `chat:quick_actions` for live clients.
- `server/pkg/db/queries/chat.sql:1638-1645` persists `quick_actions` on `chat_message`. `server/internal/handler/chat.go:2016,2035-2052` serializes that persisted field in each returned message. The message list renders `message.quick_actions` and offers regeneration (`packages/views/chat/components/chat-message-list.tsx:654-666`). Therefore a refresh result remains attached to the assistant turn and is available when history is loaded again.
- The explicit refresh path is asynchronous and reports failure through the same event channel; it does not add a user message or start a new Agent run.

## AgentFlow behavior and existing evidence

- `backend/routes/chat_api.py:368-460` has an owner/workspace-scoped endpoint. It checks Web/non-archived session, invoke permission, no active run, and exact latest completed assistant message; it revalidates membership, session, Agent permission, latest message and run state in a fresh DB session before returning results. The response is JSON and does not create a `Message` or `ChatRun`.
- `frontend/src/components/ChatWindow.tsx:128-130,206-209,218-229,345-359` stores suggestions in component-local `useState`; its effect clears them when the conversation/latest reply changes. The conversation history schema does not include generated suggestions, so refreshing the page also loses them.
- Existing evidence remains valid for the behavior it actually covers: API/MySQL 6/6 (including owner isolation, stale/busy/current-turn behavior, provider error, revocation during generation, and unchanged message/run history), prompt budget 1/1, ChatWindow 18/18, and the offline/online Chromium flow in [CHAT-2026-11-27](CHAT-2026-11-27.md), which calls the API using a deterministic local DSh fixture and sends a selected suggestion in the same conversation. These checks were not rerun in this audit.

## Acceptance decision

`CHAT-SUGGEST-01` remains **partial**. The durable association between generated suggestions and the assistant turn is part of the Mutica behavior: after refresh/reload, the same assistant message must expose its current suggestions. AgentFlow currently loses them on reload or conversation switch because it keeps them only in component state. The focused missing acceptance is persistence and history readback (including replacement on regeneration and no cross-user/session leakage), followed by a bounded browser reload check.

A real production-model or production CLI run is not a leaf-level acceptance requirement: the existing deterministic provider fixture already proves the API/UI behavior. Final assembled delivery verification remains the separate T19 gate and must not be counted as a CHAT-SUGGEST implementation gap.
