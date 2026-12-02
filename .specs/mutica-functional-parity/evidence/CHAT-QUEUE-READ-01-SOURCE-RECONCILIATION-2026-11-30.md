> Status update (2026-11-30): this file records the source gap found before product-status adjudication. The gap was closed as a documented intentional difference; see [status-model decision](CHAT-QUEUE-READ-01-STATUS-MODEL-DECISION-2026-11-30.md). `DIR-01` remains partial and T19 remains separate.

# CHAT-QUEUE-READ-01 Source Reconciliation (2026-11-30)

## Scope

Read-only source and existing-evidence reconciliation. No tests/browser flows were rerun. Fixed Mutica source SHA: `757732a205239357e8893ffbf20b8cb465bc1a83`.

## Fixed Mutica behavior

- `server/cmd/server/router.go:2352,2362–2363` registers the per-session queue snapshot, workspace pending list and has-any routes.
- `server/pkg/db/queries/chat.sql:1293–1320` includes in-flight states `queued`, `dispatched`, `running`, `waiting_local_directory` and `deferred`; sorts claimed work before deferred work, then prioritized/FIFO queued work; and excludes background quick-action generation. The per-session response includes the head's status/wait reason and each queued user's own input text.
- `chat.sql:1381–1422` scopes global list/has-any to the current workspace and creator, returns identifiers/status only, and excludes quick-action generation. `handler/chat.go:1494–1606` filters both endpoints by the caller's currently accessible Agent set.

## AgentFlow source and reused evidence

- `backend/routes/chat_api.py:181–327` implements owner/workspace session snapshot and paged global summary. Both use only `ChatRun.status IN ('queued','running')`; session order is running head, then priority/FIFO queued rows. The global response omits message bodies and filters through current Agent visibility. Offline/disabled runtime wait is surfaced as a reason on a queued head; stop is a flag on a running row.
- `backend/models/chat_run.py` has generic `queued`/`running` state handling and no explicit `dispatched`, `waiting_local_directory` or `deferred` ChatRun states. Existing evidence [CHAT-QUEUE-READ-2026-11-27](CHAT-QUEUE-READ-2026-11-27.md) covers current owner/privacy, FIFO/priority, redacted pagination, Agent visibility, has-any, offline wait display, and offline/online browser rendering. Its tests were not rerun.

## Acceptance decision

`CHAT-QUEUE-READ-01` remains **partial** for a specific source-level status-model gap, not because T19 has not run. Existing evidence demonstrates AgentFlow's current two-state model, but the fixed Mutica contract also exposes three in-flight states with distinct head ordering/wait semantics (`dispatched`, `waiting_local_directory`, `deferred`). Before signoff, either pair those states with AgentFlow behavior and test the applicable paths, or document and accept the semantic difference as intentional. Final assembled delivery verification remains T19 and is separate from this leaf decision.
