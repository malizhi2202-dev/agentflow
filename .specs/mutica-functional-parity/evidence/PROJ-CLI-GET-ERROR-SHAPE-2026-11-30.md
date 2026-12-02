# Project CLI get identifier/error mapping — 2026-11-30

## Fixed Mutica behavior

At pinned Mutica SHA `757732a205239357e8893ffbf20b8cb465bc1a83`, `project get` resolves a full UUID directly or a UUID prefix with at least four hexadecimal characters. Empty, short, and non-hex references fail in the CLI resolver before a detail request. A syntactically valid full UUID is sent to `GET /api/projects/{id}`; an unknown UUID returns HTTP 404 from `GetProject`.

## AgentFlow behavior verified

AgentFlow project IDs are positive integers and project names are also valid references. The CLI intentionally keeps this model rather than importing Mutica UUID parsing:

| Input | AgentFlow CLI behavior | Network behavior |
|---|---|---|
| `0` | Error: `project_id 必须是正整数` | No request |
| `not-a-uuid` | Treated as an exact project name; absent name returns `找不到项目` | Lists visible projects only; no detail GET |
| Missing positive numeric ID | API returns HTTP 404 | Detail GET; real CLI/MySQL 404 already covered by [admin PAT detail evidence](PROJ-CLI-GET-ADMIN-PAT-2026-11-30.md) |
| Positive integer larger than signed 64-bit range (`2**63`) | CLI fails with HTTP 404 | Real CLI → Uvicorn/FastAPI → MySQL; no HTTP 500 |

The first two cases are covered by `ProjectCliTests.test_get_rejects_zero_numeric_id_before_network_call` and `ProjectCliTests.test_get_treats_unknown_non_numeric_reference_as_name_not_project_id`. The full project CLI fake-server suite passed **23/23** with `PYTHONPATH=backend python3 -m unittest backend.tests.test_agentflow_cli_project -v`.

## Disposition and limits

- No production change was needed. Positive integer IDs, exact-name lookup, and local rejection of zero are the AgentFlow identifier contract; the UUID/prefix model is a deliberate architecture difference.
- Comparison with Mutica is pinned-source analysis. Mutica Go CLI/API tests were not run in this batch.
- The oversized-ID tuple was added to `ProjectResourceApiTests.test_project_cli_get_admin_pat_respects_private_visibility_and_hides_missing_ids`.

  ```bash
  AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' \
    PYTHONPATH=backend python3 scripts/run_backend_mysql_tests.py -m unittest \
    tests.test_project_resources.ProjectResourceApiTests.test_project_cli_get_admin_pat_respects_private_visibility_and_hides_missing_ids -v
  ```

  Result: **1/1 passed**, 16.069 seconds. That integrated method also reasserted its existing private/public/admin-PAT/missing-ID cases; only the overflow tuple is new evidence. Exact complete JSON key-set equality is intentionally not claimed; AgentFlow-specific fields are additive. Non-decimal values continue through exact-name resolution by source inspection and the separately tested unknown-name path.
- No production code changed. No T09 leaf/count change; project CLI action signoff remains **2/10** pending the separate `project get` action closure. No browser/deployment/T19 gate was run.
