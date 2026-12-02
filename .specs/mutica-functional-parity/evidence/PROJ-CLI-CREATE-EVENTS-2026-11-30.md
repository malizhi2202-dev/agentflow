# Project create and bundled resource events

Date: 2026-11-30 Asia/Shanghai  
Batch: `PROJ-CLI-CREATE-EVENTS-01`  
Mutica source: `/home/malizhi/ai/multica`, fixed SHA `757732a205239357e8893ffbf20b8cb465bc1a83`

## Contract compared

Mutica's `CreateProject` publishes `project:created`; when the create request includes resources, it publishes one `project_resource:created` event per resource after the project/resource transaction commits. AgentFlow's create route previously committed the project, its MemorySpace, and bundled resources without writing a durable project event, so other project-list clients had no notification.

AgentFlow now appends a `project/create` ChangeLog row and one `project/update` row per attached resource in the same transaction as the project, MemorySpace, and resource rows. `/api/watch` emits `project:created` for the create row and `project:updated` for the resource hints, each with a cursor ID and only `{project_id}`. The shared frontend subscription handles `project:created`, so ProjectManager refreshes its list. The create-time event is ID-only rather than Mutica's full project/resource payload; clients retrieve current details under AgentFlow's project ACL and resource redaction rules.

## RED/GREEN evidence

- Backend RED, disposable MySQL: bundled create returned no `change_log` rows instead of `[create, update, update]`; an injected failure after `append_change` was not raised because no event was appended.
- Frontend RED: after project creation the ProjectManager fetch count remained **3** rather than **4** because `project:created` was not subscribed.
- Backend GREEN: two focused `ProjectResourceApiTests` passed against disposable MySQL via `scripts/run_backend_mysql_tests.py` (**2/2**, **15.807 s**). A private project with one Git resource and one owner-bound local directory persisted one create plus two resource events; Alice and an added ProjectMember received cursor-bearing, ID-only events, while a private non-reader did not. Injecting a failure after the create ChangeLog flush left no project, MemorySpace, resource, or event rows.
- Frontend GREEN: `npm test -- --run src/__tests__/project-manager-search.test.tsx src/__tests__/project-events.test.ts` passed **9/9** in **5.89 s**; ProjectManager refetched after `project:created`.
- `npm run typecheck`, changed Python `py_compile`, scoped `git diff --check`, and the ledger checker passed. Ledger remains **80 unique leaves: 67 partial / 6 unassessed / 5 verified aligned / 2 verified intentional difference**.

## Boundaries

This closes only durable project-create notifications and bundled-resource hints. It does not close the project create CLI field/error/role matrix, the full project CLI action set, or a T09 leaf. Project CLI formal action signoff remains **0/10**. No whole-project backend/frontend suite, offline/online browser gate, deployment health gate, or T19 gate was run.
