# T09 project CLI implementation update (2026-11-29)

This note updates the earlier read-only review in `T09-CLI-PROJECT-SIGNOFF-2026-11-29.md`.

## What changed

Implemented the AgentFlow project CLI actions `create`, `list`, `get`, `update`, `status`, `delete`, plus project resource `add`, `list`, `update`, and `remove` in `scripts/agentflow_cli.py`.

All commands use the configured user's PAT and `X-Workspace-ID`. Project references accept a positive numeric ID or an exact unique project name. Resource update/removal accept a positive resource ID or a unique resource URL and keep the nested project ID in the API path. Resource add/update support the AgentFlow API's `github_repo` and `local_directory` types; they do not claim Mutica's arbitrary resource refs, labels, or daemon-ID schema.

## Verification performed

The new project CLI tests first failed because the `project resource` subcommand did not exist. After implementation:

```text
PYTHONPATH=backend python -m unittest tests.test_agentflow_cli_project tests.test_agentflow_cli -v
Ran 10 tests in 6.324s
OK
```

The 10 cases cover the six project commands, the four resource command paths, exact-name resolution and ambiguity rejection, workspace header, planning status mapping, repeated repositories on create, and request/response mapping. `python -m py_compile scripts/agentflow_cli.py` and scoped `git diff --check` also passed.

## Still not signed off

The 10 cases are CLI-to-HTTP contract evidence using a local HTTP test server. They do **not** prove the complete database persistence or role matrix, public-resource redaction, local-directory executor ownership/capability, or project-delete cleanup. A later integration test now proves one scoped cross-project boundary end to end: an owner PAT passed through the real CLI subprocess to Uvicorn/FastAPI/MySQL cannot update or delete a project B resource via project A's path; both requests return 404 and rows stay unchanged (`test_project_resources` now 22/22). This closes only that request/authorization/side-effect tuple. AgentFlow also intentionally/explicitly has only Git repository and local-directory resource types today; Mutica generic resource refs/labels/daemon-ID behavior remains an implementation difference to decide against the frozen delivery requirement.

Therefore: 10/10 command paths now have focused CLI contract coverage, but **0/10 full parity action sign-offs** are claimed from this test. Do not rerun this unchanged CLI unit suite just to refresh a percentage; rerun only when its contract or implementation changes.
