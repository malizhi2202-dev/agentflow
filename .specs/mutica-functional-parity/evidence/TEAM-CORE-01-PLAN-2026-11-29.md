# TEAM-CORE-01 — Owner / Leader / Member acceptance slice

Date: 2026-11-29 (Asia/Shanghai)  
Timebox: 16:33–18:33, at most two active hours.  
Status: active; no test has yet been run for this batch.

## Contract for this slice

- The human Team Owner manages people, Agent roster, execution profile, and manual assignment of a project task to the Team.
- Team assignment creates one leader child task and admits one queued Agent run. Repeating the same assignment reuses the active child/run and does not duplicate either.
- The Agent Leader can delegate to an authorized Agent in the same roster; dispatch outside the roster or caller's invocation rights is rejected without side effects.
- A human Team Member can read and comment on an accessible Team task. Membership does not grant Owner controls over roster, execution profile, visibility, or Team assignment.
- Role enforcement is server-side. UI tests prove the entry reaches the unified Team API, not the permission boundary by themselves.

## Source/evidence audit

- `POST /api/teams/{ref}/assign` currently calls `assign_task_to_team`, which creates/deduplicates the Leader child task, then returns without calling `queue_auto_dispatch` or scheduling the executor. The task assignment route does perform that queue step. This is the concrete gap to reproduce before changing code.
- Existing tests cover owner membership/transfer rules, Team task-to-Leader child creation and deduplication, Agent action idempotency, rejection of assignment outside the Team, Team task visibility, and T18 Team-context revoke/late-output fencing. Reuse those exact assertions where implementation and contract remain unchanged; this batch does not re-run T18 revoke tests.
- Existing UI test `teams-page.test.tsx` covers choosing a task for Team assignment and calling the unified Team endpoint. It does not prove a queued run.

## New acceptance work

1. Add a MySQL-backed API regression for Owner assignment through the Teams endpoint. Expected: one Leader child, one queued `WorkItemRun`, executor scheduling once; repeating the request yields no additional child/run.
2. Add a MySQL-backed role test for a human Team Member: accessible task read/comment succeeds; owner-only Agent roster/execution/Team assignment calls return 403 and leave Team/task/run rows unchanged.
3. Add a MySQL-backed Agent action test for Leader delegation to a roster Agent: child assignment creates one queued run; repeated action is idempotent; the existing out-of-roster rejection stays covered by its frozen assertion.
4. Run the targeted Teams UI test to confirm the existing selection flow still calls the unified endpoint.

## Exact checks

Backend, isolated disposable MySQL:

```bash
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python scripts/run_backend_mysql_tests.py -m unittest \
  tests.test_teams.TestTeamRoutes.test_owner_team_assignment_queues_one_leader_run \
  tests.test_teams.TestTeamRoutes.test_team_member_can_read_comment_but_cannot_manage \
  tests.test_teams.TestTeamDiscussion.test_leader_dispatches_rostered_agent_once
```

Frontend, only the assignment interaction:

```bash
npm test -- --run src/__tests__/teams-page.test.tsx -t '团队任务指派使用统一团队端点并传递任务 ID'
```

After the last code change, run only the failed targeted check once for a focused repair, then the listed checks and `git diff --check`. No full backend/frontend/browser suite in this batch; final broad gates remain T19.

## Outside this batch / next

- This is a primary-flow slice, not formal closure of TEAM-04, team lifecycle parity, full ACL interleavings, or T09.
- Next queued batch is `CHAT-RUNTIME-CORE-01`, then current integrated browser acceptance; other Mutica leaves and A–D remain in the full delivery goal.
