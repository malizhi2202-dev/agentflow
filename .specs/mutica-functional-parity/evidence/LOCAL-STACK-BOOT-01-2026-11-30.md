# LOCAL-STACK-BOOT-01 — current build and service restart (2026-11-30)

## Result

The requested review stack is running with the current source. Frontend production build passed; backend startup initially failed against the existing MySQL schema, then passed after repairing the startup index ordering issue.

## Startup failure and fix

The initial backend restart failed with MySQL error 1822: `work_item_source_contexts` has a composite foreign key to `(work_items.id, work_items.workspace_id)`, but the existing `work_items` table did not yet have `ux_work_items_id_workspace_id`. The ORM already declares this unique index for new tables, but `Base.metadata.create_all()` does not add indexes to existing tables. Migration 180 was scheduled after `create_all()`, so it could not repair the table before child-table creation.

`migrations.ensure_work_item_source_context_parent_index()` now provides the same idempotent index operation to both startup preflight and migration 180. `database.init_db()` runs the preflight before `Base.metadata.create_all()`; it only adds the missing unique index and does not rebuild tables or change rows. A disposable-MySQL regression first confirmed child table creation fails on the legacy schema, then passed after preflight; repeated preflight was a no-op.

## Verification

- RED/GREEN: `tests.test_migrations_discipline.TestMigrationDiscipline.test_startup_preflight_adds_composite_index_before_source_context_table_creation` — **1/1 passed** after implementation.
- `python -m py_compile backend/database.py backend/migrations.py backend/tests/test_migrations_discipline.py` — exit 0.
- `git diff --check -- backend/database.py backend/migrations.py backend/tests/test_migrations_discipline.py` — exit 0.
- `npm run build` — exit 0; TypeScript check and Vite 5.4.21 production build completed, 2906 modules transformed.
- Restarted `agentflow-backend.service` and `agentflow-frontend.service`; both active. `agentflow-mysql.service` remained active.
- `GET http://127.0.0.1:8000/api/health` — HTTP 200, `{"consistent":true,"issues":[]}`.
- `GET http://127.0.0.1:5173/api/health` — HTTP 200, `{"consistent":true,"issues":[]}`.
- `GET http://127.0.0.1:5173/` — HTTP 200.
- Production MySQL reports unique index `ux_work_items_id_workspace_id` on `(id,workspace_id)`. Startup applied ledgered migrations 178–192.

## Boundary

Only the focused startup regression ran; broad backend/frontend/browser suites remain reserved for their planned acceptance batches/T19. This record does not close the overall delivery goal.
