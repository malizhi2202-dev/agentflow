# PLG-INSTALL-01 Workspace Installation Lifecycle Evidence

Date: 2026-11-30 (Asia/Shanghai)

## Contract slice

For a workspace plugin package, members can inspect installations and read-only version previews. Owners and admins can install a published immutable version after approving exactly the scopes shown for that version, configure typed values and encrypted write-only secrets, upgrade to another immutable version with fresh consent, enable/disable, and uninstall. Old reference-only installations receive no implicit scope grants. A shared resolver rejects disabled, uninstalled, mismatched, or not-yet-reviewed installations.

## Implementation

- Migration 196 adds `plugin_installations.granted_scopes`, backfills existing rows to an empty grant, and creates `plugin_installation_secrets` with installation-scoped uniqueness and cascade cleanup. Downgrade refuses to discard nonempty grants or stored secrets.
- Workspace APIs expose installation listing and version preview to members. Mutations recheck owner/admin membership while holding the workspace admission lock and membership row lock.
- Install pins the selected published version and manifest snapshot; scope consent must exactly match the previewed version. Config values are validated against the immutable manifest. Secrets are encrypted through the configured encryption service and never returned; reads expose configured key names only.
- Upgrade selects a published version in the same workspace/package, requires fresh exact consent, carries forward only compatible non-secret values/secrets, drops stale configuration, and remains disabled if formerly enabled required config is now missing.
- Enable checks required configuration; removing a required secret disables an enabled installation. Uninstall removes the installation and its secret rows.
- The workspace package library now shows installations, previews, scope consent, configuration, lifecycle controls, and write-only secret inputs. Stale installation/preview responses cannot cross a workspace switch.

## Verification evidence

- `AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' PYTHONPATH=backend python3 scripts/run_backend_mysql_tests.py -m unittest tests.test_plugin_install_lifecycle -v` — **5/5 passed**. Covers member read-only preview and denied install; exact consent and immutable version binding; malformed configuration rejection; encrypted write-only secret handling and required-config enable gate; upgrade pruning, uninstall, installation read access without secret values, and foreign workspace isolation.
- `AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' PYTHONPATH=backend python3 scripts/run_backend_mysql_tests.py -m unittest tests.test_migrations_discipline.TestMigrationDiscipline.test_plugin_installation_lifecycle_migration_is_repeatable_and_preserves_legacy_installs -v` — **1/1 passed**. Verifies repeatable migration, legacy empty grants, and loss-preserving downgrade refusal.
- `cd frontend && npm test -- --run src/__tests__/WorkspacePluginPackageLibrary.test.tsx` — **6/6 passed**, including package publishing coverage in the same component, explicit consent, write-only secrets, lifecycle controls, and stale workspace list/preview isolation.
- `cd frontend && npm run typecheck && npm run build` — **passed**; TypeScript check and Vite production build completed (2,907 modules).
- After recording the evidence, changed Python compilation, scoped diff checks, and `scripts/check_mutica_acceptance_ledger.py` are run as closeout checks. No broad backend/frontend suite or browser/deployment gate was run.

## Status and residuals

`PLG-INSTALL-01` advances from `unassessed` to `partial evidence`, not aligned. The install/configuration lifecycle now has direct MySQL/API and UI evidence, but the frozen Mutica contract also requires disabled/uninstalled installations to invalidate real plugin calls, and the candidate contract calls for reference/in-flight behavior to be defined. AgentFlow has no plugin dispatcher or in-flight plugin executor, so this batch does not claim call rejection, cancellation, invocation logging, or runtime rollback behavior. Full offline/online browser and deployment checks remain part of T19. Plugin token, Action API/session bridge, hook dispatch, MCP grant, storage namespace and isolated surface remain separate leaves.
