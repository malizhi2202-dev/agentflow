# MySQL-only storage design

## Intent

Use MySQL as AgentFlow's only database, as requested. Runtime configuration, schema migration, test fixtures, and acceptance scripts must share the same database implementation so the project does not carry a second SQLite storage path.

## Goals

- Application startup requires a MySQL `DATABASE_URL`; missing or non-MySQL configuration fails clearly before serving requests.
- Remove unused SQLite/memory storage backend abstractions and SQLite-only database initialization branches.
- Migrations target MySQL only; dialect-specific SQLite behavior and test-only SQLite migrations are removed.
- Backend unit/API tests and E2E acceptance run against a disposable MySQL database, never the live `agentflow` schema.
- CI/local test runner creates one random `af_test_*` database per process, truncates/reset fixtures, and drops the database even after failure.

## Non-goals

- Do not migrate data: the active service already uses MySQL.
- Do not change application data behavior or introduce a second database server.
- Do not allow tests to point at the live database name.

## Approaches

1. Keep both backends and document MySQL as preferred: rejected because it preserves the duplicate implementation and doubles migration/testing obligations.
2. MySQL-only runtime, migrations, tests, and acceptance (chosen): matches the explicit request and the active deployment. It requires converting legacy SQLite fixtures and migration tests, but tests exercise the real storage engine.
3. Move to an in-memory database: rejected because it would still be a second storage implementation and would not test production behavior.

## Safety constraints

- The test runner must validate MySQL dialect, generate a random `af_test_*` schema, and refuse to truncate any other schema.
- It must use explicit create/drop privileges and never fall back to `DATABASE_URL` as the test database name.
- The application must not silently create a local file database when configuration is missing.

## Acceptance

- No runtime import/config path can select SQLite or memory storage.
- No test/E2E path creates SQLite databases or invokes SQLite migration branches.
- MySQL disposable test runner creates, uses, and drops its temporary schema; it refuses SQLite URLs and the live application database.
- Backend full suite and real browser/E2E acceptance pass against MySQL.
- Existing service starts on its current MySQL database, migration health is clean, and UI remains reachable.
