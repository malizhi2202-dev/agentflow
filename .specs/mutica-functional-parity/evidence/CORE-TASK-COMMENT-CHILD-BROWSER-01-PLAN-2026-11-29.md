# CORE-TASK-COMMENT-CHILD-BROWSER-01 bounded plan

Date: 2026-11-29
Timebox: 20:45–21:30 Asia/Shanghai (maximum 45 minutes)

## Acceptance slice

Through current Project and Task Detail UI on isolated disposable MySQL + Chromium:

1. Create a Project, create a parent task within it, and open its detail.
2. Submit one ordinary member comment and verify it is persisted and rendered.
3. Create one explicitly staged child task from the parent detail.
4. Verify child `parent_id`, Project ID, and stage through API readback; open the child and verify the parent link resolves back to the original parent.
5. Require no browser console/HTTP errors and retain a screenshot.

Run one offline path only. Reuse prior task comments/parent-child MySQL and React evidence; do not rerun them or the Team/filter browser flows.

## Stop condition

No product changes in this batch. If the UI/API path fails, inspect the exact failing boundary and make at most one minimal correction before rerunning only this path. Stop at 21:30. This does not cover comment-triggered Agent dispatch, attachments, source-context retry, or T19.
