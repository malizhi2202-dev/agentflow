# Project resource mutation events

Date: 2026-11-30 Asia/Shanghai  
Batch: `PROJ-CLI-RESOURCE-EVENTS-01`  
Mutica source: `/home/malizhi/ai/multica`, fixed SHA `757732a205239357e8893ffbf20b8cb465bc1a83`

## Contract compared

Mutica `server/internal/handler/project_resource.go` publishes `EventProjectResourceCreated`, `EventProjectResourceUpdated`, and `EventProjectResourceDeleted` after the corresponding resource operation. AgentFlow had no durable event writes in the project resource add/update/delete routes, even though `/api/watch` already provides an authenticated cursor, project ACL filtering, send-time authorization checks, and an ID-only `project:updated` event.

AgentFlow now appends a `project/update` ChangeLog row in the same SQLAlchemy transaction as each Git or local-directory resource add, update, and delete. The event actor is the authenticated writer and its payload contains only `project_id`; it does not copy a repository URL/ref, local path, executor ID, creator, or resource response into the global watch stream. `/api/watch` retains its normal current project-reader ACL and cursor. Project Detail refetches its resource list when it receives a matching project update hint, so the resource response still passes through the normal API ACL and redaction rules.

## RED/GREEN evidence

- Backend RED, disposable MySQL: `test_resource_mutations_emit_id_only_project_events_to_current_readers` found **0** ChangeLog rows after Git add/update/delete; `test_resource_add_update_delete_roll_back_when_event_append_fails` showed the event append hook was never called for add/update/delete.
- Frontend RED: the project event test expected a second resource-list fetch after a matching `project:updated`; the fetch count stayed at **1**.
- Backend GREEN: run through `scripts/run_backend_mysql_tests.py` against a random `af_test_*` schema — the two named `ProjectResourceApiTests` passed **2/2** in **18.884 s**. The live `/api/watch` checks cover owner and explicit project member delivery for private resources, exclusion of a private non-reader, public-reader delivery after visibility becomes public, event cursor IDs, and no Git ref/URL or local path in event output. Injecting a failure after ChangeLog flush proves add/update/delete all roll back without a resource row or event.
- Frontend GREEN: `npm test -- --run src/__tests__/project-detail-tabs.test.tsx` — **12/12** passed; the matching project event now triggers another GET of `/api/projects/1/resources`.
- `npm run typecheck` passed. Changed Python files passed `py_compile`; scoped `git diff --check` passed.
- `python3 scripts/check_mutica_acceptance_ledger.py` passed: **80 unique leaves: 67 partial evidence / 6 unassessed / 5 verified aligned / 2 verified intentional difference; task summary matches**.

## Boundaries

This closes only durable project-resource mutation hints and the matching detail refresh. It does not close bundled project-creation resource event parity, all ten project CLI actions, or any T09 leaf; project CLI formal action signoff remains **0/10**. No whole-project backend/frontend suite, offline/online browser gate, deployment health gate, or T19 gate was run. Those remain in their existing final scope.
