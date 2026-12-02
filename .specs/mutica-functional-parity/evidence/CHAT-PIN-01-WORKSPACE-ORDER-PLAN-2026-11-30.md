# CHAT-PIN-01 Workspace and Ordering Implementation Plan

## Goal

Match the fixed Mutica pin contract: pin identity is `(workspace, user, Agent)`, up to five pins per workspace, append order survives reload, and list/unpin remains caller-scoped with live Agent visibility checks.

## Legacy data policy

Migration 195 creates a workspace-scoped pin table and retains migration 154's global rows as a rollback/recovery source. For each legacy `(owner, Agent)` pin, copy it into each workspace the user currently belongs to, except workspace-bound system Agents are copied only into their own workspace. This keeps existing visible shortcuts available after the new scope becomes active.

When a workspace receives more than five legacy pins, activate the five most recently pinned rows. Order those five by their original `created_at` ascending (Agent ID ascending for ties), assigning positions 1–5. Preserve every original row in the legacy table; the selection is deterministic and the new five-pin limit applies per workspace.

## Implementation

1. Add failing MySQL API tests for workspace isolation, stable order, five-pin cap, idempotent re-pin at cap, and capacity freeing after unpin.
2. Add failing UI regression for honoring server pin order and refetching under a changed workspace scope.
3. Add migration 195 and ORM model for the workspace-scoped table; backfill legacy rows under the policy above and keep the legacy source table for rollback/recovery.
4. Update API reads/writes to selected workspace, append position under workspace lock, enforce the five-pin cap, and preserve owner/visibility checks. Use workspace cascade cleanup and Agent cascade cleanup.
5. Update ConversationCenter to preserve API order and reload when the active workspace changes.
6. Run only the focused MySQL pin/migration tests and ConversationCenter test file, then typecheck and build if UI behavior changes. Record results; T19 remains separate.

## Acceptance

- Alice's pins in workspace A never appear in workspace B, and switching back restores A's ordered list.
- The first five new pins succeed; a sixth distinct pin returns a clear 409. Re-pinning an existing row remains successful at capacity. Unpinning one frees one slot.
- Position order remains stable after list/history reload and is reflected by the new-chat picker.
- Legacy rows copy into eligible memberships, workspace-bound system rows stay in their bound workspace, and over-cap source rows remain intact in the retained legacy table.
- Revoked Agents are hidden but their owner can unpin; foreign users cannot unpin; deleting a workspace or Agent cleans active scoped rows.
