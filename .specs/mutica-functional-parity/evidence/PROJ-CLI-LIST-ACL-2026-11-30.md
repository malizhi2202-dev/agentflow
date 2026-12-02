# Project CLI list visibility and public redaction — 2026-11-30

## Scope

Verify project-list visibility and public-row redaction through the real AgentFlow CLI without changing the project access policy.

## Acceptance evidence

- Added `ProjectResourceApiTests.test_project_cli_list_visibility_and_public_redaction`. It runs the actual CLI as Alice (project owner) and Bob (workspace peer) against local Uvicorn/FastAPI backed by disposable MySQL.
- Alice sees her private project, another private project where Bob is not a member, and her public project.
- Bob sees the private project where he is an explicit `ProjectMember` and the public project where he is a workspace member but not a project member. Bob does not see Alice's other private project.
- A project owned by Bob in another workspace is absent from Alice's selected-workspace list even after Alice is explicitly added to that project's `ProjectMember` rows. Workspace scoping takes precedence over project membership.
- Bob's public project row omits `owner_id`, lead fields, Agent/workflow/scene IDs; its repository resource URL is blank and resource `id`, `executor_id`, and `created_by` are absent. Alice's same public project row retains owner metadata and the repository URL.
- Command:

  ```bash
  AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' \
    python3 scripts/run_backend_mysql_tests.py -m unittest \
    tests.test_project_resources.ProjectResourceApiTests.test_project_cli_list_visibility_and_public_redaction -v
  ```

- Result: **1/1 passed**, 11.751 seconds. No production code was changed.
- Frozen evidence reused: public detail redaction/cross-workspace CLI evidence; project API workspace isolation; CLI status/filter/ordering evidence. Those tests were not rerun.

## Limits

- The checked-in Mutica list uses workspace membership; AgentFlow additionally applies explicit project membership and public visibility. This evidence records the AgentFlow behavior but does not decide whether this authorization-axis difference is an intentional Mutica deviation.
- Admin-specific CLI list authority, response fields/count shape, pagination comparison and the full project CLI matrix remain open. No T09 leaf/count or formal project CLI action signoff changed; project CLI remains **0/10**. Browser, deployment and T19 gates were not run.
