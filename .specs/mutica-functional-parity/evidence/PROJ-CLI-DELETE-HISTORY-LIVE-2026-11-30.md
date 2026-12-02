# Project CLI delete history and cleanup acceptance (2026-11-30)

## Scope and source contract

Exercise the real `project delete` CLI against a project with dependent task/chat/resource/memory data. The fixed Mutica source (`757732a205239357e8893ffbf20b8cb465bc1a83`) has `runProjectDelete` call `DELETE /api/projects/{uuid}`; the server requires workspace owner/admin, clears chat-session project context and project-scoped views in a transaction, deletes the project, commits, and publishes `project:deleted`. The direct handler test expects a plain project member to receive 403. Mutica Go tests were not run.

Source inspection clarifies the data-retention contract: Mutica migration 034 declares `issue.project_id REFERENCES project(id) ON DELETE SET NULL`; the delete handler explicitly clears `chat_session.project_id`; migration 065 declares project resources `ON DELETE CASCADE`. AgentFlow's corresponding task/conversation detach and resource cascade are therefore aligned at the relationship level in this tested tuple. Relevant source: [Mutica project migration 034](/home/malizhi/ai/multica/server/migrations/034_projects.up.sql:19), [project resource migration 065](/home/malizhi/ai/multica/server/migrations/065_project_resources.up.sql:5), [Mutica delete handler](/home/malizhi/ai/multica/server/internal/handler/project.go:600), [AgentFlow delete route](/home/malizhi/ai/agentflow/backend/routes/projects_api.py:1265).

This acceptance records AgentFlow's observed behavior and does not declare the action or its lifecycle differences signed off.

## Scenario and assertions

`ProjectResourceApiTests.test_project_cli_delete_retains_history_and_cleans_project_data` prepares a project with a project member, task, conversation, Git resource, MemorySpace entry, indexed document, document chunk, and a real file under the configured memory upload root. It invokes the real CLI as Bob (project member) and then as Alice (owner), using PATs through local Uvicorn/FastAPI and disposable MySQL.

- Bob's delete fails with HTTP 404; project/task/conversation/resource rows and the document file remain.
- Alice's delete succeeds. The project, ProjectMember, Git resource, MemorySpace, entry, document, and chunk rows are removed; the stored document file is unlinked.
- The WorkItem and Conversation rows remain with their original titles and workspace IDs; each `project_id` is set to null.
- The referenced Agent remains.

## Verification

```text
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python3 scripts/run_backend_mysql_tests.py -m unittest tests.test_project_resources.ProjectResourceApiTests.test_project_cli_delete_retains_history_and_cleans_project_data -v
```

Result: disposable MySQL **1/1 passed** in 12.766 seconds. The existing direct API history test and ten-action bare CLI delete were inspected and reused; this test adds the real CLI boundary and the combined retention/cascade/file assertions.

## Limits and disposition

- This verifies the normal file cleanup path, not an injected unlink failure, transaction rollback, public outsider, cross-workspace identity, or global-admin delete.
- Task/conversation retention and resource cascade are not recorded as differences: the fixed Mutica schema/handler and this AgentFlow live test both retain durable history and clear project associations, and both cascade project resources. Remaining differences/tuples include the tested project-member denial status (AgentFlow 404 vs Mutica handler test 403), public-viewer denial, cross-workspace identity, global-admin delete, saved-view behavior, and AgentFlow's post-commit memory-document file cleanup/failure semantics.
- These comparisons plus one live flow do not sign off the full action matrix. Mutica Go tests were not run.
- Project CLI formal signoff remains **0/10**; T09 remains **67 partial evidence / 6 unassessed / 5 verified aligned / 2 verified intentional difference**. No leaf state changed.
