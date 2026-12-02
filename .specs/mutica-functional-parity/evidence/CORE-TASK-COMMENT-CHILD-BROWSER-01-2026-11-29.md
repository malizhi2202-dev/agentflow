# CORE-TASK-COMMENT-CHILD-BROWSER-01 result

Date: 2026-11-29
Plan: [bounded plan](CORE-TASK-COMMENT-CHILD-BROWSER-01-PLAN-2026-11-29.md)

## Result

The focused offline Chromium path passed through the current Project and Task Detail UI on disposable MySQL + FastAPI/Vite:

- Created a Project and parent task from the Project Tasks tab.
- Posted one ordinary member comment; the response and rendered comment card matched, and the comment appeared in the parent task activity timeline.
- Created a Stage 1 child from parent detail.
- API readback retained the child `parent_id`, `project_id`, and `stage=1`.
- Opened the child and verified the parent link points to the original parent.
- Chromium reported `errors=[]`.

Output:

```json
{"passed":true,"mode":"offline","projectId":1,"parentId":1,"childId":2,"commentId":1,"stage":1,"screenshot":"/tmp/agentflow-task-comment-child-offline.png","errors":[],"checks":["project-parent-task-create","ordinary-comment-persist-and-render","comment-in-task-timeline","staged-child-project-and-parent-link","open-child-parent-backlink"]}
```

Screenshot: `/tmp/agentflow-task-comment-child-offline.png`.

## Command and harness note

```bash
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' \
TASK_COMMENT_CHILD_UI_ONLY=1 BROWSER_ACCEPTANCE_MODE=offline \
python3 -u scripts/e2e/run_browser_acceptance.py
```

The first two attempts exposed a harness selector/lifecycle issue around the create-child submit waiter, not a service failure: the page remained open through form entry but the unscoped role selector led to a masked page-close rejection. The flow now targets `.task-child-create button[type="submit"]` and handles waiter rejection without obscuring the click error. The final scoped flow passed. `node --check` and `py_compile` passed.

## Boundary

This verifies ordinary comment and staged parent/child UI behavior for one Project task. It does not test comment attachments, Agent-triggered comment dispatch, comment-source snapshot retry, role/revoke matrices, or T19. Existing focused MySQL and React suites were reused, not rerun.
