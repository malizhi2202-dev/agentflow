# PLG-INSTALL-01 workspace plugin installation lifecycle

## Scope and contract

This bounded slice implements the `PLG-INSTALL-01` contract in `.specs/mutica-functional-parity/CANDIDATE-LEAVES.md` against immutable package versions already delivered by `PLG-PKG-01`.

- Workspace members can list installations and preview a published version. Preview is read-only and includes the exact version, digest, manifest, and requested scopes.
- Only workspace owners/admins can install, upgrade, configure, enable, disable, and uninstall. Installation/upgrade require explicit approval of exactly the scopes in that immutable manifest; a stale or foreign version is rejected.
- Installations bind to one exact `PluginPackageVersion`. Upgrade updates that binding in place. Values are validated against the bound manifest. Secret values are encrypted at rest and never returned; only configured secret keys are reported.
- Required configuration must exist before enabling. Disabling blocks future resolution through the common enabled-installation guard. Uninstall removes the installation and its secrets while preserving published package versions.
- The existing package delete gate continues to block package deletion while an installation exists.

## Decisions and limits

- Reuse `plugin_installations`; add `granted_scopes` and an encrypted per-installation secret table in migration 196. Existing installation references backfill to an empty consent set, so this change never invents grants.
- Keep package lifecycle APIs workspace scoped. Do not mount or execute plugin tools here. PLG-TOKEN/ACTION/HOOK/MCP/STORAGE/SURFACE remain separate leaves. AgentFlow has no plugin dispatcher yet, so this slice cannot claim cancellation of already-running plugin calls; there is no in-flight plugin execution to cancel.
- Upgrade prunes values/secrets whose keys are absent or whose field type changed in the new manifest. It requires a fresh exact-scope approval. Uninstall cascades secrets; it does not delete the package or unrelated workspace data.
- Do not alter the broad existing dirty working tree or commit unrelated files. The current work branch is `codex/wsp02-share-links`; record only this plan's evidence and changed files.

## Task 1 — API and MySQL lifecycle

1. Add failing MySQL/API tests for read-only preview, role and workspace isolation, exact-scope consent, install/upgrade version binding, config validation and encrypted secret behavior, enable/disable/uninstall, and enabled-resolution guard.
2. Run the new test module and observe expected feature failures.
3. Add migration 196 and models; implement workspace-scoped lifecycle service/routes.
4. Add migration-discipline assertions and run the focused MySQL/API plus migration tests.

**Expected:** preview leaves installation/secret counts unchanged; unauthorized or stale scopes never mutate; install and upgrade bind the requested immutable version; plaintext secrets are absent from database and all API responses; only managers mutate; a disabled or uninstalled installation cannot resolve.

## Task 2 — Workspace settings lifecycle UI

1. Add failing component tests for preview/consent, install/upgrade, settings save, secret masking/clear, enable/disable/uninstall, and member read-only behavior.
2. Run the focused component test and observe expected UI failures.
3. Extend `WorkspacePluginPackageLibrary` with installed-state detail, a version preview/consent dialog, config controls, and manager actions.
4. Run its focused component test, then typecheck/build.

**Expected:** a member can inspect the exact version and scopes but sees no mutation controls; a manager must review preview and confirm scopes before install/upgrade; secret values are write-only and clear only on explicit action.

## Acceptance commands

```text
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' PYTHONPATH=backend python3 scripts/run_backend_mysql_tests.py -m unittest tests.test_plugin_install_lifecycle -v
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' PYTHONPATH=backend python3 scripts/run_backend_mysql_tests.py -m unittest tests.test_migrations_discipline.TestMigrationDiscipline.test_plugin_installation_lifecycle_migration_is_repeatable_and_preserves_legacy_installs -v
cd frontend && npm test -- --run src/__tests__/WorkspacePluginPackageLibrary.test.tsx
cd frontend && npm run typecheck && npm run build
python3 -m py_compile backend/models/plugin_package.py backend/services/plugin_installations.py backend/routes/plugin_packages_api.py backend/migrations.py backend/tests/test_plugin_install_lifecycle.py
git diff --check -- <this batch's changed files>
python scripts/check_mutica_acceptance_ledger.py
```

The existing PLG-PKG-01 acceptance (focused MySQL 6/6 and UI 2/2) is frozen and will be reused; do not rerun it unless a regression touches its implementation. Full offline/online browser and deployment gates remain at T19.

## Review focus

Scope consent must be exact, workspace and package/version relationships must be rechecked under the admission lock, no secret may enter JSON/config snapshots/logs, and disabled/uninstalled rows must fail closed. Keep package publishing semantics unchanged.
