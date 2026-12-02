# CORE-PRIMARY-01 — primary workflow checkpoint

Date: 2026-11-29 Asia/Shanghai  
Scope: current-code project tasks, private Agent chat, and scenario invocation. This is a bounded core-path checkpoint, not T09 signoff or T19 delivery acceptance.

## Result

- Backend/API: the eight selected MySQL-backed cases passed. A ninth case for chat `@scene` invocation exposed a reproducible `NameError` before the repair; after the repair, that same case passed. The eight already-passing cases were not rerun because the change only touched the chat direct-scene call path.
- Frontend: **4 test files / 50 tests passed**.
- Core path status: **accepted at the API and React component-test level**, with the browser-integrated, real CLI and final deployment checks still open below.
- T09 remains **71 partial / 8 unassessed / 1 aligned**. These checks do not change any T09 leaf to aligned.

## Exact commands and outputs

The MySQL test runner created and removed a random `af_test_*` database using the local MySQL server. It did not select or write to the database named in the connection URL.

1. Selected project/task/chat/scene cases:

   ```bash
   AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' \
   python scripts/run_backend_mysql_tests.py -m unittest \
     tests.test_workspace_task_scope.WorkspaceTaskScopeTests.test_task_creation_rejects_revoked_workspace_and_project_access \
     tests.test_task_project_reassignment.TaskProjectReassignmentTests.test_project_member_revocation_hides_tasks_and_blocks_status_mutation \
     tests.test_task_activity_timeline.TaskActivityTimelineTests.test_timeline_merges_persisted_sources_pages_stably_and_enforces_task_visibility \
     tests.test_v25_assign_run.TestRunFromAssignment.test_creator_can_directly_complete_and_reopen_through_route \
     tests.test_v25_assign_run.TestRunFromAssignment.test_assignment_automatically_queues_accepted_task \
     tests.test_chat_queue.ChatQueueTests.test_web_conversation_handoff_persists_and_queue_uses_selected_agent \
     tests.test_chat_events.ChatEventStreamTests.test_other_user_and_admin_cannot_subscribe_to_private_conversation \
     tests.test_project_planning.ProjectPlanningApiTests.test_project_scene_http_invocation_executes_with_project_memory_and_persists_scope
   ```

   Output: `Ran 8 tests in 21.165s` / `OK`.

2. Direct scene invocation from chat, first run (pre-fix):

   ```bash
   AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' \
   python scripts/run_backend_mysql_tests.py -m unittest \
     tests.test_public_agent_chat_tools.PublicAgentChatToolsTests.test_chat_at_public_scene_runs_for_caller_and_returns_output_without_task_or_owner_data
   ```

   Output: `ERROR`, `NameError: name 'actor' is not defined` in `ChatService._complete_direct_scene_mention` while checking the caller's selected workspace. This was a product failure, not a harness/environment failure.

3. The same direct-scene case after the focused repair:

   Same command as #2. Output: `Ran 1 test in 8.967s` / `OK`.

4. Current frontend component behavior:

   ```bash
   cd frontend
   npm test -- src/__tests__/project-detail-tabs.test.tsx \
     src/__tests__/task-detail-actions.test.tsx \
     src/__tests__/ConversationCenter.test.tsx \
     src/__tests__/orchestration-run-history.test.tsx
   ```

   Output: `Test Files 4 passed (4)`, `Tests 50 passed (50)`, duration `19.47s`.

## Repair made

`_complete_direct_scene_mention` already used the authenticated request actor to preserve the selected workspace before checking whether the caller may invoke the chat Agent. The helper signature omitted `actor`, and both the normal and queued-resume call sites omitted the argument, so the direct scene path crashed before authorization/execution. The helper now accepts the actor and both call sites pass it through. No other behavior changed.

## Covered assertions

- Project-scoped task creation succeeds for an authorized member and produces no row after project/workspace access is revoked during creation; an explicit project member can list/read the task and loses access after revocation.
- Task status transitions and accepted Agent assignment are available; accepted assignment produces one queued run. Activity timeline returns status, comment, run and user-facing execution events with stable paging and task visibility checks.
- A user may continue the same conversation with a different selected Agent; the durable queued run records that Agent. Another user and an administrator cannot subscribe to the private conversation's event stream.
- Project→Scene invocation uses caller project/workspace access, project memory, and persists the run scope. A public chat Agent can invoke a visible scene for the caller, return the scene output to that caller's chat message, and does not create a task or read the scene owner's private memory.
- React component tests cover project task filters/paging and scene invocation, task details including the seven status choices, parent and execution log, Agent selection in a web conversation, and scenario run history.

## Explicit residuals

- The API/React component batch above uses mocked frontend API boundaries. Separate focused current-version Chromium evidence now covers the Project/task/Scene/chat slice in [CORE-BROWSER-01](CORE-BROWSER-01-2026-11-29.md) and the integrated Project task → detail → human/Agent assignment path in [CORE-ASSIGN-BROWSER-01](CORE-ASSIGN-BROWSER-01-2026-11-29.md). These are bounded browser records, not a broad full-project rerun.
- Browser run output is deterministic fixture output; no real DSh/Codex/Hermes provider was exercised. Real CLI execution, worker recovery, real provider failure/fallback, cross-runtime facts, and end-to-end persistence remain in their named T09/A–D batches.
- Full backend, frontend, offline/online browser, and deployment health gates remain for T19. Mutica parity and all eight unassessed leaves remain open.
