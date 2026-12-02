# CORE-TASK-TEAM-ASSIGN-UI-01 result

Date: 2026-11-29
Plan: [bounded plan](CORE-TASK-TEAM-ASSIGN-UI-01-PLAN-2026-11-29.md)

## Result

Task Detail now lists Teams the caller may assign to, alongside human and Agent assignees. The directory response includes a caller-specific `can_assign_tasks` capability: admins, owners, and regular members may assign; public-only viewers may not. The UI further requires an active Team with a configured visible leader, posts through the existing revision-aware assignment action, and renders the Team name after readback. The assignment API remains the enforcement boundary.

The added React regression was first run before the implementation and failed because the Team option was missing. After the fix, the focused regression passed, followed by the complete Task Detail action test file (**29/29**). A disposable-MySQL API test passed for owner, regular member, public-only viewer, and admin directory capability values (**1/1**).

## Verification

- `npm test -- --run src/__tests__/task-detail-actions.test.tsx` — **29/29 passed**.
- `npm run typecheck` — passed.
- `npx eslint src/pages/TaskDetail.tsx src/__tests__/task-detail-actions.test.tsx` — passed.
- `AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python3 scripts/run_backend_mysql_tests.py -m unittest tests.test_teams.TestTeamRoutes.test_team_directory_marks_task_assignment_capability_without_exposing_membership` — **1/1 passed**.
- `python3 scripts/check_mutica_acceptance_ledger.py` — 80 unique leaves: 71 partial evidence / 8 unassessed / 1 verified aligned.
- Scoped `git diff --check` — passed.

## Boundary

This closes the Task Detail UI/API-directory gap for choosing an authorized Team. Team dispatch behavior is covered by existing backend/React evidence. A full browser flow that chooses a Team from Project task detail and observes Leader dispatch is still open, as are the same-fixture Mutica differential and the wider ISS-02/PRO-04 matrices. This batch did not repeat CORE-ASSIGN-BROWSER-01.
