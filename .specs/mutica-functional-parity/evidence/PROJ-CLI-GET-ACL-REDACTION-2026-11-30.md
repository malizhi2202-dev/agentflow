# Project detail CLI ACL and public redaction — 2026-11-30

## Scope

Verify public-project detail shaping and cross-workspace denial through the real AgentFlow CLI, reusing frozen evidence for owner-by-name and ProjectMember-by-ID lookups.

## Contract verified

- Existing owner lookup by unique project name and ProjectMember lookup by numeric ID remain covered by the frozen real ten-action CLI/MySQL flow; unique and ambiguous name resolution remain covered by the existing fake-server tests.
- A public reader can get a project in the selected workspace but receives no `owner_id`, lead kind/ID, Agent/workflow/scene IDs, or MemorySpace owner ID.
- For project resources, the public response omits resource IDs, executor IDs and creators, blanks repository/local-directory URLs, and exposes only `path_configured` for the local path.
- A numeric project ID from a different workspace returns HTTP 404 through the CLI.

## Acceptance evidence

- Command:

  ```bash
  AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' \
    python3 scripts/run_backend_mysql_tests.py -m unittest \
    tests.test_project_resources.ProjectResourceApiTests.test_project_cli_delete_denies_public_viewer_and_cross_workspace_identity -v
  ```

  Result: **1/1 passed**, 12.533 seconds, using an identity-only PAT, the real CLI process, local Uvicorn/FastAPI and disposable MySQL. The test queried a public project containing a Git repository, a local-directory resource and a visible MemorySpace, asserted every listed redaction, then verified a foreign-workspace project ID was not readable. Existing assertions also confirmed public/cross-workspace delete denials leave all target rows intact.
- Frozen evidence reused: `test_project_cli_all_ten_actions_round_trip_through_live_api_and_mysql` covers owner-by-name and ProjectMember-by-ID detail reads; `test_get_resolves_exact_project_name_then_reads_numeric_id` and `test_get_rejects_ambiguous_name_without_reading_an_arbitrary_project` cover CLI name resolution. These were not rerun.
- `python3 -m py_compile backend/tests/test_project_resources.py`, scoped `git diff --check`, and the T09 ledger consistency check passed.

## Limits

- This closes only the public redaction and cross-workspace get tuples. Admin detail response, malformed numeric IDs, complete Mutica response-shape comparison, and full project CLI signoff remain open.
- No T09 leaf/count or project CLI formal signoff change; project CLI remains **0/10**. No browser, deployment, or T19 gate was run.
