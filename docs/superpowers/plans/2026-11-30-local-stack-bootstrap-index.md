# Local stack startup schema bootstrap fix

- Batch: `LOCAL-STACK-BOOT-01`
- Timebox: 2026-11-30 00:33–01:30 Asia/Shanghai.
- User requirement: rebuild frontend and restart backend on 8000 plus frontend on 5173, with both endpoints healthy for review.
- Observed blocker: Vite build passed. Backend systemd log reports MySQL 1822 when `Base.metadata.create_all()` creates `work_item_source_contexts` against an existing `work_items` table that lacks `ux_work_items_id_workspace_id`. `create_all()` creates this index for a new table but does not add it to an existing table; migration 180 runs after `create_all()` and therefore cannot repair the upgrade path before the failure.
- Implementation: add an idempotent MySQL startup preflight for the existing-table index, then run ORM `create_all()` and the normal migration ledger in the existing order. Do not rebuild tables or alter user data.
- Test-first: add `TestMigrationDiscipline.test_startup_preflight_adds_composite_index_before_source_context_table_creation`. In an isolated disposable schema, create minimal `workspaces` and legacy `work_items(id, workspace_id)` tables without the composite index, assert ORM source-context table creation is rejected by MySQL, call the preflight, then require that ORM table creation succeeds and the exact index columns exist.
- Acceptance: run only that named test through `scripts/run_backend_mysql_tests.py`; then Python compilation and scoped `git diff --check`. Restart only `agentflow-backend.service` and `agentflow-frontend.service`; leave MySQL running. Require both services active, direct and proxied `/api/health` HTTP 200 with `consistent=true`, and frontend `/` HTTP 200.
- Out of scope: full test suites, migration rewrite/reordering, database cleanup/rebuild, T19.
