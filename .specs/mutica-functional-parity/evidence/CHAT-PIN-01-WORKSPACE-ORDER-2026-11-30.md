# CHAT-PIN-01 workspace isolation and ordering acceptance

## Contract

Mutica reference: `757732a205239357e8893ffbf20b8cb465bc1a83`.

Pins are scoped to `(workspace_id, user_id, agent_id)`, have a five-item limit, append in stable persisted order, and are listed/removed only for the caller in the selected workspace. Current Agent visibility is checked on write and read. Workspace and Agent deletion clean active pins.

The legacy AgentFlow table does not record a workspace. Migration 195 therefore creates `chat_agent_workspace_pins` and keeps `chat_agent_pins` as a rollback/recovery source. Each legacy non-system pin is copied to every workspace the owner currently belongs to; workspace-bound Mika pins are copied only to Mika's workspace. If a workspace has over five legacy pins, the five most recent are activated in original chronological order (Agent ID breaks timestamp ties). No legacy row is deleted.

## Implementation

- Added the workspace-scoped SQLAlchemy model and migration 195, including `(workspace, owner, Agent)` uniqueness, stable position indexing, and workspace/Agent cascade cleanup.
- Scoped the list, pin and unpin API to the active workspace and caller. Pinning rechecks membership and Agent visibility while holding the workspace admission lock, appends the next position, permits idempotent re-pin at capacity, and returns HTTP 409 with a clear message for a sixth distinct pin.
- The ConversationCenter renders in server-persisted order and reloads pins when the active workspace changes. A 409 detail is displayed to the user.
- Plan and migration policy: [implementation plan](CHAT-PIN-01-WORKSPACE-ORDER-PLAN-2026-11-30.md).

## Verification

Commands run from the AgentFlow workspace:

```text
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' PYTHONPATH=backend python3 scripts/run_backend_mysql_tests.py -m unittest tests.test_chat_agent_pinning tests.test_migrations_discipline.TestMigrationDiscipline.test_chat_agent_pin_workspace_backfill_is_ordered_capped_reentrant_and_preserves_legacy -v
Ran 7 tests ... OK

cd frontend && npm test -- --run src/__tests__/ConversationCenter.test.tsx
Test Files 1 passed; Tests 11 passed

cd frontend && npm run typecheck && npm run build
tsc --noEmit passed; Vite production build passed (2907 modules)

python3 -m py_compile backend/models/chat_agent_pin.py backend/routes/chat_api.py backend/migrations.py backend/tests/test_chat_agent_pinning.py backend/tests/test_migrations_discipline.py
git diff --check -- <changed implementation and test files>
Both passed.
```

The MySQL cases exercise workspace isolation, caller isolation, stable append order, the five-pin cap, idempotent re-pin at cap, capacity after unpin, visibility revocation, Agent cleanup, and migration backfill/re-entry/downgrade preservation. The React cases exercise persisted ordering and a workspace switch reload. Existing offline/online browser evidence from 2026-11-27 covers the earlier global-pin contract only; it was not reused as proof of the newly added workspace behavior. T19 will run the required final offline/online browser gates against the assembled delivery version.

## Result and limits

`CHAT-PIN-01` is **verified aligned** for its frozen leaf contract based on the direct MySQL/API, migration, React UI, source and build evidence above. T19 same-delivery-version regression, full browser gates, and deployment health remain separate and open; this signoff does not seal T09 or the overall goal.
