# CHAT-PIN-01 source-contract reconciliation (2026-11-30)

## Fixed Mutica source

Checked Mutica commit `757732a205239357e8893ffbf20b8cb465bc1a83` directly:

- `server/cmd/server/router.go:2366–2368` registers list, pin and unpin.
- `server/internal/handler/chat_pinned_agent.go` resolves chat-visible Agents in the selected workspace; list results are ordered; new pins append at `MAX(position)+1`; repeated pins are idempotent; the server caps the list at **5**; inaccessible pins do not appear and can be removed.
- `server/pkg/db/queries/chat_pinned_agent.sql` filters by both `workspace_id` and `user_id`, preserves position order, and deletes only the matching workspace/user/Agent pin.
- `server/migrations/152_chat_pinned_agent.up.sql` stores `workspace_id`, `user_id`, `agent_id`, and `position`; migration 153 indexes workspace/user/position. Workspace deletion explicitly removes workspace pins.
- `packages/views/chat/components/quick-agent-bar.tsx` presents the ordered five-Agent quick-chat strip for the current workspace.

## Current AgentFlow implementation

- `backend/models/chat_agent_pin.py` has unique `(owner_id, agent_id)` and `created_at`, with no workspace or position column.
- Migration 154 creates the same global-per-user key and cascades when the Agent is deleted.
- `backend/routes/chat_api.py` filters by the caller and currently visible Agent. Pin/unpin are idempotent/owner-scoped; revoked public Agents are hidden but can be unpinned. There is no five-pin limit or workspace partition.
- `frontend/src/pages/ConversationCenter.tsx` puts pinned Agents in a priority group in the new-chat picker, but derives their order from the general Agent directory rather than persisted pin position.
- Existing backend, UI and offline/online browser records prove those current user-global behaviors; they do not prove Mutica workspace isolation, cap, ordered append, or workspace cleanup.

## Acceptance consequence

`CHAT-PIN-01` remains `partial evidence`. Its parity contract must include the `(workspace, user)` identity, maximum five active pins, stable append order, current-workspace readback, visibility revalidation, user-only unpin, and workspace/Agent cleanup. The existing migration cannot infer which workspace each historical pin was created in; it stored no workspace context. A migration policy must be selected before changing the persistence model. No product code or tests changed during this reconciliation.
