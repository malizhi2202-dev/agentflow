# Concurrent project partial updates (2026-11-30)

## Scope

Resolve concurrent updates to different project fields through the project API used by the CLI. This checks disjoint-field updates; it does not claim same-field conflict detection or an optimistic version/ETag contract.

## Fixed-source comparison

- Baseline Mutica source: `757732a205239357e8893ffbf20b8cb465bc1a83`.
- Mutica `UpdateProject` reads a project, copies its complete current row into `UpdateProjectParams`, changes only supplied values in that copy, then calls `UpdateProject`. The generated SQL writes the full description/icon/lead/date set. The handler does not row-lock that read. Two overlapping requests that both read the old row can therefore overwrite a disjoint field from the earlier request.
- AgentFlow selects the project `FOR UPDATE` and mutates only keys present in the second request body. The later request waits for the first transaction, then applies its patch to the committed row.

## Verification

- Added `ProjectResourceApiTests.test_concurrent_project_partial_updates_preserve_disjoint_fields`. The test holds the first description update after its locked row has been changed, confirms the second request reaches the project route but cannot finish while that lock is held, then releases it and verifies both requests return HTTP 200 and both new field values persist.
- Disposable-MySQL live API test passed **1/1** in **16.512 s**. No production code changed.
- Reproduction: `AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' PYTHONPATH=backend python3 scripts/run_backend_mysql_tests.py -m unittest tests.test_project_resources.ProjectResourceApiTests.test_concurrent_project_partial_updates_preserve_disjoint_fields -v`.

## Disposition

The safer serialized partial-update behavior is an intentional AgentFlow difference. Concurrent updates to disjoint fields retain both changes instead of allowing an old full-row copy to overwrite one. Concurrent writes to the same field remain last-writer-wins; conflict detection is not claimed. This does not sign off `project update` or promote a T09 leaf. Reuse this evidence unless the route's update/locking strategy changes.
