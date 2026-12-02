# PRO-02 project owner handoff acceptance (2026-11-30)

## Decision

Mutica's workspace-role-only project access remains the fixed source behavior. AgentFlow's finer project owner/member axis is an explicit product difference. The owner handoff lifecycle is now implemented conservatively: ownership of the project and its project memory moves together; the former owner becomes an ordinary project member; private or owner-bound execution links block transfer rather than transferring access.

## Evidence

- Disposable MySQL `tests.test_project_members`: **8/8**, OK. Covers existing member behavior plus successful owner transfer/readback, stable memory/document/chunk identity and content, former-owner read-only boundary, local-directory/active-file-operation/private-Agent/private-scene blockers with no mutation, non-owner and invalid/current/inactive/cross-workspace recipient rejection, workspace-admin transfer, concurrent attempts with one winner, and rollback when audit persistence fails after the database flush.
- Disposable MySQL `tests.test_project_file_operations`: **8/8**, OK. Confirms file-operation lifecycle remains compatible with the shared project/workspace lock used to serialize handoff against new work.
- Frontend `ProjectMembers.test.tsx` and `project-detail-tabs.test.tsx`: **13/13**, OK. Covers eligible options, named confirmation, success refresh/readback, blocker feedback, and existing Project Detail tabs/resource/task behavior.
- `npm run build`: exit 0; TypeScript check passed and Vite production build transformed 2,907 modules.
- Changed Python `py_compile`, scoped `git diff --check`, and new-file whitespace checks passed.
- `python3 scripts/check_mutica_acceptance_ledger.py`: **80 unique leaves**, **67 partial evidence / 6 unassessed / 5 verified aligned / 2 verified intentional difference**; the current task summary matches the ledger.

## Acceptance result and limits

`PRO-02` advances from `partial evidence` to `verified intentional difference`: the owner/member authorization axis is the accepted AgentFlow product model, and the formerly missing transfer/readback lifecycle now has direct API/MySQL/UI evidence. The conservative blockers avoid inheriting the former owner's local directory, inaccessible private Agent, or scene.

No offline/online browser run, deployment health check, full backend/frontend suite, or Mutica Go test was performed in this bounded batch. Those remain part of T19 or the previously recorded fixed-source review. This signoff does not seal T09 or complete the overall delivery goal.

## Reproduction commands

```sh
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' PYTHONPATH=backend \
  python3 scripts/run_backend_mysql_tests.py -m unittest tests.test_project_members -q
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' PYTHONPATH=backend \
  python3 scripts/run_backend_mysql_tests.py -m unittest tests.test_project_file_operations -q
cd frontend && npm test -- src/__tests__/ProjectMembers.test.tsx src/__tests__/project-detail-tabs.test.tsx
cd frontend && npm run build
```
