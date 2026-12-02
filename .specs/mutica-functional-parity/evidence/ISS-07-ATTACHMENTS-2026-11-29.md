# ISS-07 Task Attachment Slice (2026-11-29)

## Mutica reference

- Fixed Mutica commit: `757732a205239357e8893ffbf20b8cb465bc1a83`.
- `server/internal/handler/file.go::UploadFile` accepts issue-scoped multipart uploads and enforces a 100 MiB request limit; `/api/issues/{id}/attachments` lists issue-level files. `DeleteAttachment` restricts deletion to the uploader or workspace owner/admin and removes the object after the metadata transaction. Attachment reads first pass the issue/workspace visibility gate; the generic capability route provides short-lived authenticated-download handoff for native clients.
- This implementation is the task-level user upload slice. It does not claim comment attachment parity, Agent task-token uploads, object-store URL modes, signed capability parity, or attachment-change realtime events.

## AgentFlow implementation

- Added MySQL migration `178_task_attachments` for task attachment metadata and a durable cleanup queue. A composite `(work_item_id, workspace_id)` foreign key prevents cross-workspace attachment rows.
- Added task-scoped `POST/GET /api/tasks/{task_id}/attachments`, `GET /api/tasks/{task_id}/attachments/{attachment_id}/download`, and `DELETE /api/tasks/{task_id}/attachments/{attachment_id}`.
- Upload, list, and download recheck current task visibility under the same task/workspace authorization path used by task reads. Project members can read files attached to tasks they can read. Delete is limited to the uploader, workspace owner/admin, or platform admin. The response's `can_delete` field is a UI hint; the delete route enforces authorization independently.
- Files use UUID-generated names beneath a per-workspace/per-task local directory. Original filenames are metadata only. Download is authenticated, attachment-disposition, `nosniff`, and `no-store`. Upload rejects empty files and files above the Mutica 100 MiB limit.
- Deleting a file or task enqueues a durable unlink intent. Workspace deletion also queues task file cleanup before cascading task metadata; the existing cleanup worker retries filesystem errors.
- Task detail now shows a compact attachment section with multi-file upload, download links, uploader/admin delete controls, and server-returned permission state.

## Evidence

- RED: before the route existed, the three initial upload/list/download/delete flow tests returned `404 Not Found` on `POST /api/tasks/{id}/attachments`.
- MySQL: `AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/agentflow' python scripts/run_backend_mysql_tests.py -m unittest tests.test_task_attachments -v` — **6/6 OK**. Covers upload/list/download/delete, hidden-task 404s, project member read but no delete of another member's file, wrong-task ID isolation, empty/oversized upload rejection, task-delete cleanup, and cleanup queue processing.
- MySQL migration discipline: the combined `tests.test_task_attachments tests.test_migrations_discipline` run completed **14/14 OK**, including idempotent/order/down-registration checks for migration 178.
- Workspace cascade cleanup: `python scripts/run_backend_mysql_tests.py -m unittest tests.test_workspaces_api.WorkspacesApiTests.test_workspace_owner_delete_removes_workspace_tasks_and_memberships -v` — **1/1 OK**; task file metadata is cascaded and its local file is removed through the durable cleanup queue.
- Frontend: `npm test -- --run src/__tests__/TaskAttachments.test.tsx src/__tests__/task-detail-actions.test.tsx` — **24/24 passed**; `npm run typecheck`, targeted ESLint, and `npm run build` passed.
- Isolated Chromium: `TASK_ATTACHMENTS_UI_ONLY=1 BROWSER_ACCEPTANCE_MODE=offline|online AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python3 scripts/e2e/run_browser_acceptance.py` — offline and online each exited 0 with `passed=true`, `errors=[]`. Each path created a disposable MySQL schema and temporary service stack, then exercised task detail empty state, multipart upload and metadata, authenticated same-origin download with exact bytes plus `no-store`/`nosniff` headers, and UI deletion back to empty state. Screenshots: `/tmp/agentflow-task-attachments-offline.png` and `/tmp/agentflow-task-attachments-online.png`. Browser plugin was not available in this session; repository Playwright/Chromium harness was used.

## Remaining ISS-07 acceptance

- Comment-level attachments, Agent-originated upload, Mutica object-store/capability URL modes, and attachment-change realtime event parity remain unimplemented or unverified.
- The MySQL tests cover visibility and delete-role boundaries, but do not yet cover credentials revoked mid-download, concurrent attachment deletion versus task deletion, or cross-workspace destructive races.
- ISS-07 remains `partial`; this evidence is a bounded local implementation slice, not a Mutica parity signoff or T09 closure.
