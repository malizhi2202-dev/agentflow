# SCX-LIFECYCLE-01 focused lifecycle acceptance

Date: 2026-11-29
Timebox: 19:05–19:07 Asia/Shanghai (closed early after the two planned tuples passed)
Plan: [SCX-LIFECYCLE-01 plan](SCX-LIFECYCLE-01-PLAN-2026-11-29.md)

## Reused evidence

- `ISS-07-ATTACHMENTS-2026-11-29.md`: existing ordinary task-attachment access, deletion, and cleanup behavior.
- `SCX-01-COMMENT-ATTACHMENTS-2026-11-29.md`: existing comment attachment capture/clone, cleanup worker, and offline/online browser flow.
- Neither prior suite was rerun.

## New acceptance tuples

1. `test_revoked_project_member_cannot_download_comment_attachment`: a project member can initially fetch the file; after their project membership is removed, a fresh request is denied with 404 and the existing attachment/file remains intact.
2. `test_concurrent_task_and_unbound_comment_attachment_delete_cleanup`: two independent authenticated requests race to delete the task and its unbound comment attachment. The task deletion returns 204; the attachment deletion returns either 204 or 404 based on lock order; neither response is 5xx; metadata is gone and durable cleanup removes the uploaded file.

Command:

```bash
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' \
python3 scripts/run_backend_mysql_tests.py -m unittest \
  tests.test_task_attachments.TaskAttachmentTests.test_revoked_project_member_cannot_download_comment_attachment \
  tests.test_task_attachments.TaskAttachmentTests.test_concurrent_task_and_unbound_comment_attachment_delete_cleanup -v
```

Result: **2/2 passed** against the disposable MySQL test database. The race outcome allowed by the test was observed as valid; both authenticated requests completed without 5xx and cleanup left no file/metadata.

Static checks:

- `python3 -m py_compile backend/tests/test_task_attachments.py` — passed.
- `git diff --check -- backend/tests/test_task_attachments.py .specs/DELIVERY-STATUS.md .specs/mutica-functional-parity/evidence/SCX-LIFECYCLE-01-PLAN-2026-11-29.md` — passed.

## Scope limits

- Revocation is checked before a new HTTP download request. This does not cancel a stream after it has already passed authorization and opened the file.
- These two tuples do not establish Mutica daemon-queue equivalence, source-snapshot retention signoff, the complete attachment ACL matrix, or same-delivery-version acceptance.
- No product implementation changed in this batch; only the focused tests and acceptance records changed. SCX-01 remains `partial evidence`.
